import subprocess
from dataclasses import asdict, dataclass, field, replace
from io import BytesIO

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.signal import butter, sosfiltfilt

from ..planning.score import DEFAULT_WEIGHTS, Score, Weights, score_cue, score_edge
from ..planning.settings import BAR_COUNTS, SYNC
from . import RATE, boundary_model, dj
from .analysis import ADAPTIVE_WINDOW, Analysis, Section
from .cues import BEATS, FADE, WINDOW, Candidate, candidates, validate
from .quality import measure
from .stretch import CONTEXT, RAMP, available, stretch

ENGINE = "relay-0.11.0" if boundary_model.MODEL is not None else "relay-0.11.0-rules"
LAYER_SECONDS = 6.0
JOIN = RATE // 10
PREVIEWS = ("original", "fixed", "smart")
FIXED_FADE = 4.0


@dataclass(frozen=True)
class Transition:
    method: str
    reason: str
    overlap: float
    tempo: float | None
    exit: float
    entry: float
    end: float
    skipped_out: float
    skipped_in: float
    score: Score
    rate_a: float = 1
    rate_b: float = 1
    version: str = ENGINE
    technique: str = "legacy"
    bars: int | None = None
    candidate_id: str = ""
    outgoing_id: str = ""
    incoming_id: str = ""
    incoming_end: float = 0.0
    gain_envelope: str = "equal-power"
    eq: dict[str, float] = field(default_factory=dict)
    fallback_reason: str | None = None
    auto_dj: bool = False
    section_model: str | None = None
    section_score: float | None = None
    incoming_level_change_db: float | None = None


def fallback(a, b, end, entry, reason, weights, *, fade=None):
    seconds = FADE if fade is None else fade
    cue = Candidate(
        end - seconds, end, entry, None, 0, max(0, a.end - end), max(0, entry - b.start), seconds
    )
    return Transition(
        "Short fade" if fade is None else "Custom fade",
        reason,
        seconds,
        None,
        end - seconds,
        entry,
        end,
        cue.skipped_out,
        cue.skipped_in,
        score_cue(a.outro, b.intro, cue, weights),
    )


def reliable(s: Section):
    return (
        s.bpm
        and s.tempo_confidence >= 0.85
        and s.phase_confidence >= 0.68
        and s.bar_confidence >= 0.18
        and len(s.bars) >= 4
    )


def _layered(p):
    return replace(
        p,
        gain_envelope="three-band",
        eq={"cutoff_hz": dj.LOW, "high_hz": dj.HIGH},
        reason=p.reason + " Treble enters first. The melody and bass hand over separately.",
    )


def plan(
    a: Analysis,
    b: Analysis,
    length_a: float,
    length_b: float,
    tolerance: float = 0.03,
    *,
    end: float | None = None,
    entry: float | None = None,
    fade: float | None = None,
    weights: Weights = DEFAULT_WEIGHTS,
) -> Transition:
    validate(length_a, length_b, end, entry, tolerance)
    automatic = end is None and entry is None and fade is None

    def native(reason):
        if (
            automatic
            # Keep at least a second of unblended music between two automatic joins.
            and min(a.end - a.start, b.end - b.start) >= 2 * LAYER_SECONDS + 1
            and length_a - a.end <= WINDOW
            and b.start <= WINDOW
        ):
            edge = fallback(a, b, a.end, b.start, reason, weights, fade=LAYER_SECONDS)
            return _layered(replace(edge, method="6 s EQ blend"))
        return fallback(
            a, b, length_a if end is None else end, entry or 0, reason, weights, fade=fade
        )

    if fade is not None:
        if not 0.5 <= fade <= 6:
            raise ValueError("Set a native fade between 0.5 and 6 seconds.")
        return native("Your selected fade length keeps both tracks at their original tempos.")

    out, intro = a.outro, b.intro
    if (
        out.ambiguous
        or intro.ambiguous
        or (
            out.bpm
            and intro.bpm
            and 1.9 <= max(out.bpm, intro.bpm) / min(out.bpm, intro.bpm) <= 2.1
        )
    ):
        return native("Possible half or double tempo. Both tempos stay unchanged.")
    if not (reliable(out) and reliable(intro)):
        return native("Uncertain beat or bar position. Both tempos stay unchanged.")
    tempo = (out.bpm + intro.bpm) / 2
    rates = tempo / out.bpm, tempo / intro.bpm
    if max(abs(r - 1) for r in rates) > tolerance:
        return native("Tempo gap exceeds the stretch limit. Both tempos stay unchanged.")
    edge = score_edge(a, b, length_a, length_b, end=end, entry=entry, weights=weights)
    if edge is None:
        if end is not None or entry is not None:
            return native(
                "No steady four-bar blend at these cues. Keeping your edit at native tempo."
            )
        return native("No steady four-bar blend preserves both boundaries. Keeping the full songs.")
    if not available():
        return native("Rubber Band is unavailable. Both tempos stay unchanged.")
    cue, score = edge
    edge = Transition(
        "Beat matched",
        "Steady downbeats and close tempos allow a four-bar blend.",
        BEATS * 60 / tempo,
        tempo,
        cue.exit,
        cue.entry,
        cue.end,
        cue.skipped_out,
        cue.skipped_in,
        score,
        *rates,
    )
    return _layered(edge) if automatic else edge


def _source_gain(y):
    level = pyln.Meter(RATE).integrated_loudness(y)
    if not np.isfinite(level):
        raise ValueError("No measurable loudness. Choose a different recording.")
    gain = min(10 ** (min(6, -17 - level) / 20), 0.89 / np.abs(y).max())
    return np.float32(gain)


def balance(y):
    return y * _source_gain(y)


def envelope(y, size=1500):
    width = int(np.ceil(len(y) / size))
    peaks = np.maximum.reduceat(np.max(abs(y), axis=1), np.arange(0, len(y), width))
    return np.rint(peaks * 1000).astype(int).tolist()


def _blend(a, b, p):
    """Apply stereo-linked offline EQ and level automation to the overlap only."""
    if p.gain_envelope == "three-band":
        return dj.blend(a, b, p)
    u = np.linspace(0, 1, len(a), dtype=np.float32)[:, None]
    if p.gain_envelope == "layered":
        # Hold both upper bands at equal power across the middle 40%.
        # Only the bass crosses during that hold, limiting competing kicks.
        def angle(t):
            t = t.clip(0, 1)
            return t * t * (3 - 2 * t) * (np.pi / 2)

        upper = (angle(u / 0.3) + angle((u - 0.7) / 0.3)) / 2
        lower = angle((u - 0.45) / 0.1)
        sos = butter(2, p.eq["cutoff_hz"], fs=RATE, output="sos").astype(np.float32)
        for layer, curve in ((a, np.cos), (b, np.sin)):
            low = sosfiltfilt(sos, layer, axis=0)
            layer[:] = (layer - low) * curve(upper) + low * curve(lower)
        return
    if p.technique in {"bass", "eq"}:
        hz, db = p.eq.get("cutoff_hz", 0), p.eq.get("depth_db", 0)
        if not (30 <= hz <= 500 and -24 <= db < 0):
            raise ValueError("Invalid EQ settings.")
        sos = butter(2, hz, fs=RATE, output="sos").astype(np.float32)
        depth = 1 - 10 ** (db / 20)
        # Swap bass near the midpoint. Broad EQ gradually makes room throughout.
        t = ((u - 0.4) * 5).clip(0, 1) if p.technique == "bass" else u
        handoff = t * t * (3 - 2 * t)
        for layer, amount in ((a, handoff), (b, 1 - handoff)):
            layer -= depth * amount * sosfiltfilt(sos, layer, axis=0)
    if p.gain_envelope == "linear":
        a *= 1 - u
        b *= u
    else:
        if p.gain_envelope == "smoothstep":
            u = u * u * (3 - 2 * u)
        angle = u * (np.pi / 2)
        a *= np.cos(angle)
        b *= np.sin(angle)


def clip(a, b, overlap, beats_a, beats_b, *, adaptive=None):
    """Adaptive calls supply owned buffers so validation can inspect both faded layers."""
    n = round(overlap * RATE)
    left = len(a) - n
    samples = np.zeros((left + len(b), 2), np.float32)
    if adaptive is None:
        a, b = a.copy(), b.copy()
    handoff = None
    if n and adaptive is not None:
        handoff = _blend(a[-n:], b[:n], adaptive)
    elif n:
        angle = np.linspace(0, np.pi / 2, n, dtype=np.float32)[:, None]
        a[-n:] *= np.cos(angle)
        b[:n] *= np.sin(angle)
    else:
        # Suppress clicks at a hard cut without moving the start of either track.
        a[-88:] *= np.linspace(1, 0, 88)[:, None]
        b[:88] *= np.linspace(0, 1, 88)[:, None]
    a[:441] *= np.linspace(0, 1, 441)[:, None]
    b[-441:] *= np.linspace(1, 0, 441)[:, None]
    samples[: len(a)] = a
    peaks_a = envelope(samples)
    samples.fill(0)
    samples[left:] = b
    peaks_b = envelope(samples)
    samples[: len(a)] += a
    if not np.isfinite(samples).all():
        raise ValueError("Render failed. Check the input files.")
    duration = len(samples) / RATE
    return samples, {
        "duration": duration,
        "start": left / RATE,
        "overlap": n / RATE,
        **({"bass_handoff": handoff} if handoff is not None else {}),
        "peaks": [peaks_a, peaks_b],
        "beats": [
            [x for x in beats_a if 0 <= x < len(a) / RATE],
            [left / RATE + x for x in beats_b if 0 <= x < len(b) / RATE],
        ],
    }


def ramp_time(seconds, rate):
    # Inverse of the integrated linear ramp, measured away from the overlap.
    if seconds <= 0:
        return seconds / rate
    if seconds >= RAMP * (1 + rate) / 2:
        return seconds + RAMP * (1 - rate) / 2
    return 2 * seconds / (rate + np.sqrt(rate**2 + 2 * (1 - rate) * seconds / RAMP))


def _legacy(a, b, analysis_a, analysis_b, p, checkpoint, weights):
    beats_a, beats_b = analysis_a.outro.beats, analysis_b.intro.beats
    if p.tempo:
        lo = round((p.exit - CONTEXT) * RATE)
        start, stop = round(p.entry * RATE), round(p.end * RATE)
        hi = start + round((CONTEXT + p.overlap * p.rate_b) * RATE)
        try:
            stretched_a = stretch(a[lo:stop], p.rate_a, False)
            checkpoint()
            stretched_b = stretch(b[start:hi], p.rate_b, True)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            p = fallback(
                analysis_a,
                analysis_b,
                p.end,
                p.entry,
                "Stretch verification failed. Both tempos stay unchanged.",
                weights,
            )
    if not p.tempo:
        start, stop = round(p.entry * RATE), round(p.end * RATE)
        lo = max(0, stop - 14 * RATE)
        hi = min(len(b), start + 14 * RATE)
    checkpoint()
    left, right = balance(a[lo:]), balance(b[:hi])
    unwarped = [t - lo / RATE for t in beats_a]
    original = clip(left, right, 0, unwarped, beats_b)
    # Fixed comparison always uses natural source boundaries and native tempo.
    # Extend through long silent tails or pickups so an otherwise valid
    # manual trim is not rejected by a silent reference window.
    fixed_lo = max(0, min(len(a) - 14 * RATE, round((analysis_a.end - 4) * RATE)))
    fixed_hi = min(len(b), max(14 * RATE, round((analysis_b.start + 4) * RATE)))
    fixed = clip(
        left if fixed_lo == lo else balance(a[fixed_lo:]),
        right if fixed_hi == hi else balance(b[:fixed_hi]),
        FIXED_FADE,
        [t - fixed_lo / RATE for t in beats_a],
        beats_b,
    )
    checkpoint()
    if p.tempo:
        anchor = len(stretched_a) / RATE - p.overlap
        time_a = [anchor - ramp_time(p.exit - t, p.rate_a) for t in beats_a]
        time_b = [
            p.overlap + ramp_time(t - p.entry - p.overlap * p.rate_b, p.rate_b) for t in beats_b
        ]
        smart = clip(
            balance(stretched_a), balance(stretched_b), p.overlap, time_a, time_b, adaptive=p
        )
    else:
        smart = clip(
            balance(a[lo:stop]),
            balance(b[start:hi]),
            p.overlap,
            [t for t in unwarped if t < (stop - lo) / RATE],
            [t - p.entry for t in beats_b],
            adaptive=p,
        )
    return p, (original, fixed, smart)


def _warp(y, rate, incoming):
    if rate == 1:
        return y
    try:
        result = stretch(y, rate, incoming)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise ValueError("Stretch processing failed.") from error
    expected = (len(y) / RATE - CONTEXT) / rate + CONTEXT + (1 - rate) * RAMP / 2
    if (
        result.ndim != 2
        or result.shape[1] != 2
        or abs(len(result) - round(expected * RATE)) > 1
        or not np.isfinite(result).all()
    ):
        raise ValueError("Stretch returned invalid stereo audio or duration.")
    return result


def _synced_gain(warped, body):
    # Respect the same peak ceiling as the streamed body before blending.
    # Separate reductions avoid allocating a full-length absolute-value buffer.
    peak = max(float(body.max()), -float(body.min()), 1e-9)
    return np.float32(min(_source_gain(warped), 0.89 / peak))


def _preview_context(native, warped, overlap, incoming):
    """Mirror the export's native body and 100 ms join outside a tempo ramp."""
    if native is warped:
        return warped
    # Work from the unchanged end towards the overlap on either layer.
    if incoming:
        native, warped = native[::-1], warped[::-1]
    stop = len(warped) - overlap - round(RAMP * RATE)
    if stop < JOIN or stop > len(native):
        raise ValueError("Insufficient native context for a preview splice.")
    output = warped.copy()
    start = stop - JOIN
    output[:start] = native[:start]
    fade = np.linspace(0, 1, JOIN, dtype=np.float32)[:, None]
    output[start:stop] = native[start:stop] * (1 - fade) + warped[start:stop] * fade
    return output[::-1] if incoming else output


def _adaptive(a, b, aa, bb, p, checkpoint, *, continuous=False):
    """Render the selected plan once, keeping source and output layers for validation."""
    start, stop = round(p.entry * RATE), round(p.end * RATE)
    n = round(p.overlap * RATE)
    if not 0 <= n <= ADAPTIVE_WINDOW * RATE or (n == 0) != (p.technique == "cut"):
        raise ValueError("Invalid transition duration.")
    if any(not 0.95 - 1e-12 <= r <= 1.05 + 1e-12 for r in (p.rate_a, p.rate_b)):
        raise ValueError("Tempo change exceeds the hard stretch limit.")
    if p.technique != "dj" and bool(p.tempo) != (p.technique in SYNC):
        raise ValueError("Technique and tempo settings disagree.")
    if abs(p.end - p.exit - p.overlap * p.rate_a) > 1 / RATE:
        raise ValueError("Outgoing cue span disagrees with the playback rate.")
    if abs(p.incoming_end - p.entry - p.overlap * p.rate_b) > 1 / RATE:
        raise ValueError("Incoming cue span disagrees with the playback rate.")
    if p.tempo:
        if p.bars not in BAR_COUNTS or abs(p.overlap * p.tempo - 240 * p.bars) > 1e-6:
            raise ValueError("Transition span disagrees with the beat count.")
        lo = round((p.exit - CONTEXT) * RATE)
        hi = start + round((CONTEXT + p.overlap * p.rate_b) * RATE)
    else:
        if p.rate_a != 1 or p.rate_b != 1:
            raise ValueError("Native transitions must preserve both tempos.")
        context = max(14 * RATE, n + round(CONTEXT * RATE))
        lo, hi = max(0, stop - context), min(len(b), start + context)
    if not (0 <= lo < stop <= len(a) and 0 <= start < hi <= len(b)):
        raise ValueError("Transition extends beyond the available audio.")
    source_a, source_b = a[lo:stop], b[start:hi]
    out = _warp(source_a, p.rate_a, False)
    checkpoint()
    intro = _warp(source_b, p.rate_b, True)
    if min(len(out), len(intro)) < n + RATE // 2:
        raise ValueError("Insufficient audio around the overlap.")
    if p.tempo:
        gain_a = _synced_gain(out, a[:stop])
        gain_b = _synced_gain(intro, b[start:])
        # Continuous export joins while streaming, shortening joins for close neighbors.
        if not continuous:
            out = _preview_context(source_a, out, n, False)
            intro = _preview_context(source_b, intro, n, True)
    else:
        gain_a, gain_b = _source_gain(out), _source_gain(intro)
    checkpoint()
    anchor = (len(out) - n) / RATE
    time_a = [anchor - ramp_time(p.exit - t, p.rate_a) for t in aa.outro.beats]
    time_b = [
        p.overlap + ramp_time(t - p.entry - p.overlap * p.rate_b, p.rate_b) for t in bb.intro.beats
    ]
    left, right = out * gain_a, intro * gain_b
    smart = clip(left, right, p.overlap, time_a, time_b, adaptive=p)
    smart[1]["source_gains"] = [float(gain_a), float(gain_b)]
    layers = (
        (source_a[-round(n * p.rate_a) :], out[-n:], left[-n:]),
        (source_b[: round(n * p.rate_b)], intro[:n], right[:n]),
    )
    return smart, layers


def _master(previews, max_bytes=None):
    # Stereo PCM16 WAVs have four bytes per frame and a 44-byte header each.
    if max_bytes is not None and sum(44 + 4 * len(x[0]) for x in previews) > max_bytes:
        raise ValueError("Previews exceed the session workspace. Try a shorter transition.")
    headroom = min(1, 0.89 / max(np.max(np.abs(audio)) for audio, _ in previews))
    meter = pyln.Meter(RATE)
    levels = [meter.integrated_loudness(item[0]) for item in previews]
    if not np.isfinite(levels).all():
        raise ValueError("No measurable loudness in a preview. Try a different cue.")
    for (audio, data), level in zip(previews, levels, strict=True):
        gain = headroom * 10 ** ((min(levels) - level) / 20)
        audio *= gain
        if "source_gains" in data:
            data["source_gains"] = [g * float(gain) for g in data["source_gains"]]
        data["peaks"] = [
            np.rint(np.array(row) * gain).astype(int).tolist() for row in data["peaks"]
        ]


def _inspect(smart, p, layers):
    # Use the actual delivery codec, including quantization. Rejected trials stay in RAM.
    audio, data = smart
    with BytesIO() as wav:
        sf.write(wav, audio, RATE, format="WAV", subtype="PCM_16")
        wav.seek(0)
        decoded, _ = sf.read(wav, dtype="float32")
    return measure(decoded, round(data["start"] * RATE), p, layers)


def _sections(a, b, p):
    section = a.middle if p.auto_dj and a.middle else a.adaptive_outro or a.outro
    return replace(a, outro=section), replace(b, intro=b.adaptive_intro or b.intro)


def render_variant(a, b, analysis_a, analysis_b, p, checkpoint=lambda: None, *, continuous=False):
    """Render one validated, peak-controlled comparison. No retries or disk writes."""
    checkpoint()
    smart, layers = _adaptive(
        a, b, *_sections(analysis_a, analysis_b, p), p, checkpoint, continuous=continuous
    )
    _master((smart,))
    checkpoint()
    _inspect(smart, p, layers)
    return smart


def _trials(chosen, alternatives):
    """Try at most three ranked candidates. Reserve one native fade and one cut."""
    ranked = (chosen, *alternatives)
    attempts = list(ranked[:3])
    for technique in ("native", "cut"):
        if not any(p.technique == technique for p in attempts):
            fallback = next((p for p in ranked if p.technique == technique), None)
            if fallback:
                attempts.append(fallback)
    return attempts


def _checked_previews(a, b, aa, bb, chosen, alternatives, checkpoint, max_bytes):
    # Natural reference material stays constant across durations and cue edits.
    lo = max(0, min(len(a) - 14 * RATE, round((aa.end - 4) * RATE)))
    hi = min(len(b), max(14 * RATE, round((bb.start + 4) * RATE)))
    if max_bytes is not None and 4 * (2 * (len(a) - lo + hi) - 4 * RATE) > max_bytes:
        raise ValueError("Reference previews exceed the session workspace.")
    left, right = balance(a[lo:]), balance(b[:hi])
    beats_a = [t - lo / RATE for t in aa.outro.beats]
    failures = []
    for p in _trials(chosen, alternatives):
        checkpoint()
        try:
            smart, layers = _adaptive(a, b, aa, bb, p, checkpoint)
            previews = (
                clip(left, right, 0, beats_a, bb.intro.beats),
                clip(left, right, FIXED_FADE, beats_a, bb.intro.beats),
                smart,
            )
            checkpoint()
            _master(previews, max_bytes)
            checkpoint()
            metrics = _inspect(smart, p, layers)
        except ValueError as error:
            failures.append({"candidate_id": p.candidate_id, "reason": str(error)})
            continue
        if failures:
            p = replace(p, fallback_reason=failures[0]["reason"])
        return p, previews, {"attempts": failures, "metrics": metrics}
    raise ValueError(f"No transition passed validation. {failures[-1]['reason']}")


def render(
    a,
    b,
    analysis_a,
    analysis_b,
    directory,
    tolerance=0.03,
    *,
    end=None,
    entry=None,
    fade=None,
    weights=DEFAULT_WEIGHTS,
    checkpoint=lambda: None,
    max_bytes=None,
    planned: Transition | None = None,
    alternatives: tuple[Transition, ...] = (),
):
    checkpoint()
    length_a, length_b = len(a) / RATE, len(b) / RATE
    p = planned or plan(
        analysis_a,
        analysis_b,
        length_a,
        length_b,
        tolerance,
        end=end,
        entry=entry,
        fade=fade,
        weights=weights,
    )
    quality = None
    if p.technique == "legacy":
        p, previews = _legacy(a, b, analysis_a, analysis_b, p, checkpoint, weights)
        _master(previews, max_bytes)
        options = candidates(analysis_a, analysis_b, length_a, length_b)
    else:
        analysis_a, analysis_b = _sections(analysis_a, analysis_b, p)
        p, previews, quality = _checked_previews(
            a, b, analysis_a, analysis_b, p, alternatives, checkpoint, max_bytes
        )
        options = [
            c
            for bars in BAR_COUNTS
            for c in candidates(
                analysis_a, analysis_b, length_a, length_b, bars=bars, window=ADAPTIVE_WINDOW
            )
            if c.end >= max(length_a - WINDOW, CONTEXT + FADE)
            and c.entry <= min(WINDOW, length_b - CONTEXT - FADE)
        ]
    checkpoint()
    result = {
        "plan": asdict(p),
        "settings": {"end": end, "entry": entry, "tolerance": tolerance, "fade": fade},
        "cues": {
            "ends": list(dict.fromkeys(c.end for c in options)),
            "entries": list(dict.fromkeys(c.entry for c in options)),
            "last_sound": analysis_a.end,
            "first_sound": analysis_b.start,
            "confidence": [
                {
                    "tempo": s.tempo_confidence,
                    "phase": s.phase_confidence,
                    "bar": s.bar_confidence,
                    "missing": s.missing,
                    "ambiguous": s.ambiguous,
                    "key": s.features.key.name if s.features and s.features.key else None,
                    "key_confidence": s.features.key.confidence
                    if s.features and s.features.key
                    else 0,
                }
                for s in (analysis_a.outro, analysis_b.intro)
            ],
        },
    }
    if quality:
        result["quality"] = quality
    for key, (audio, data) in zip(PREVIEWS, previews, strict=True):
        checkpoint()
        sf.write(directory / f"{key}.wav", audio, RATE, subtype="PCM_16")
        result[key] = data
    return result
