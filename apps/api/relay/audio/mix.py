import subprocess
from dataclasses import asdict, dataclass

import numpy as np
import pyloudnorm as pyln
import soundfile as sf

from ..planning.score import DEFAULT_WEIGHTS, Score, Weights, score_cue, score_edge
from . import RATE
from .analysis import Analysis, Section
from .cues import BEATS, FADE, Candidate, candidates, validate
from .stretch import CONTEXT, RAMP, available, stretch

ENGINE = "relay-0.5.0"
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

    def native(reason):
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
    return Transition(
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


def balance(y):
    level = pyln.Meter(RATE).integrated_loudness(y)
    if not np.isfinite(level):
        raise ValueError("No measurable loudness. Choose a different recording.")
    gain = min(10 ** (min(6, -17 - level) / 20), 0.89 / np.abs(y).max())
    return y * np.float32(gain)


def envelope(y, size=1500):
    width = int(np.ceil(len(y) / size))
    peaks = np.maximum.reduceat(np.max(abs(y), axis=1), np.arange(0, len(y), width))
    return np.rint(peaks * 1000).astype(int).tolist()


def clip(a, b, overlap, beats_a, beats_b):
    """Return stereo samples and separate, post-fader visual envelopes."""
    n = round(overlap * RATE)
    left = len(a) - n
    samples = np.zeros((left + len(b), 2), np.float32)
    a, b = a.copy(), b.copy()
    if n:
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
        smart = clip(balance(stretched_a), balance(stretched_b), p.overlap, time_a, time_b)
    else:
        smart = clip(
            balance(a[lo:stop]),
            balance(b[start:hi]),
            p.overlap,
            [t for t in unwarped if t < (stop - lo) / RATE],
            [t - p.entry for t in beats_b],
        )
    # Stereo PCM16 WAVs have four bytes per frame and a 44-byte header each.
    previews = (original, fixed, smart)
    if max_bytes is not None and sum(44 + 4 * len(x[0]) for x in previews) > max_bytes:
        raise ValueError("Previews exceed the session workspace. Try a shorter transition.")
    checkpoint()
    options = candidates(analysis_a, analysis_b, length_a, length_b)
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
    headroom = min(1, 0.89 / max(np.max(np.abs(audio)) for audio, _ in previews))
    meter = pyln.Meter(RATE)
    levels = [meter.integrated_loudness(item[0]) for item in previews]
    if not np.isfinite(levels).all():
        raise ValueError("No measurable loudness in a preview. Try a different cue.")
    for key, (audio, data), level in zip(PREVIEWS, previews, levels, strict=True):
        gain = headroom * 10 ** ((min(levels) - level) / 20)
        audio *= gain
        data["peaks"] = [
            np.rint(np.array(row) * gain).astype(int).tolist() for row in data["peaks"]
        ]
        checkpoint()
        sf.write(directory / f"{key}.wav", audio, RATE, subtype="PCM_16")
        result[key] = data
    return result
