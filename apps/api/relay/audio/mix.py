import subprocess
from dataclasses import asdict, dataclass

import numpy as np
import pyloudnorm as pyln
import soundfile as sf

from . import RATE
from .analysis import Analysis, Section
from .stretch import CONTEXT, RAMP, available, stretch

ENGINE = "relay-0.1.2"


@dataclass(frozen=True)
class Transition:
    method: str
    reason: str
    overlap: float
    tempo: float | None
    exit: float
    entry: float
    rate_a: float = 1
    rate_b: float = 1
    version: str = ENGINE


def fallback(length, reason):
    return Transition("Short fade", reason, 1.2, None, length - 1.2, 0)


def reliable(s: Section):
    return (
        s.bpm
        and s.tempo_confidence >= 0.85
        and s.phase_confidence >= 0.68
        and s.bar_confidence >= 0.18
        and len(s.bars) >= 4
    )


def plan(
    a: Analysis, b: Analysis, length_a: float, length_b: float, tolerance: float = 0.03
) -> Transition:
    out, intro = a.outro, b.intro
    if not (reliable(out) and reliable(intro)):
        return fallback(length_a, "Uncertain beat or bar position. Both tempos stay unchanged.")
    tempo = (out.bpm + intro.bpm) / 2
    rates = tempo / out.bpm, tempo / intro.bpm
    if max(abs(r - 1) for r in rates) > tolerance:
        return fallback(
            length_a, "Tempo gap exceeds the stretch limit. Both tempos stay unchanged."
        )
    size_a, size_b = 16 * 60 / out.bpm, 16 * 60 / intro.bpm
    cue = min(out.bars, key=lambda t: abs(t + size_a - length_a))
    head = min(intro.bars, key=lambda t: abs(t - b.start))
    if (
        abs(cue + size_a - length_a) > 0.08
        or abs(head - b.start) > 0.06
        or cue < CONTEXT
        or length_b - b.start - size_b < CONTEXT
    ):
        return fallback(length_a, "A four-bar blend could cut music. Keeping both song boundaries.")
    if not available():
        return fallback(length_a, "Rubber Band is unavailable. Both tempos stay unchanged.")
    return Transition(
        "Beat matched",
        "Steady downbeats and close tempos allow a four-bar blend.",
        16 * 60 / tempo,
        tempo,
        cue,
        b.start,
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
    checkpoint=lambda: None,
    max_bytes=None,
):
    checkpoint()
    p = plan(analysis_a, analysis_b, len(a) / RATE, len(b) / RATE, tolerance)
    beats_a, beats_b = analysis_a.outro.beats, analysis_b.intro.beats
    if p.tempo:
        lo = round((p.exit - CONTEXT) * RATE)
        entry = round(p.entry * RATE)
        hi = entry + round((CONTEXT + p.overlap * p.rate_b) * RATE)
        try:
            stretched_a = stretch(a[lo:], p.rate_a, False)
            checkpoint()
            stretched_b = stretch(b[entry:hi], p.rate_b, True)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            p = fallback(len(a) / RATE, "Stretch verification failed. Both tempos stay unchanged.")
    if not p.tempo:
        lo = max(0, len(a) - 14 * RATE)
        hi = min(len(b), 14 * RATE)
    checkpoint()
    left, right = balance(a[lo:]), balance(b[:hi])
    unwarped = [t - lo / RATE for t in beats_a]
    original = clip(left, right, 0, unwarped, beats_b)
    if p.tempo:
        anchor = len(stretched_a) / RATE - p.overlap
        time_a = [anchor - ramp_time(p.exit - t, p.rate_a) for t in beats_a]
        time_b = [
            p.overlap + ramp_time(t - p.entry - p.overlap * p.rate_b, p.rate_b) for t in beats_b
        ]
        smart = clip(balance(stretched_a), balance(stretched_b), p.overlap, time_a, time_b)
    else:
        smart = clip(left, right, p.overlap, unwarped, beats_b)
    # Stereo PCM16 WAVs have four bytes per frame and a 44-byte header each.
    if max_bytes is not None and sum(44 + 4 * len(x[0]) for x in (original, smart)) > max_bytes:
        raise ValueError("Previews exceed the session workspace. Try a shorter transition.")
    checkpoint()
    result = {"plan": asdict(p)}
    headroom = min(1, 0.89 / max(np.max(np.abs(original[0])), np.max(np.abs(smart[0]))))
    meter = pyln.Meter(RATE)
    levels = [meter.integrated_loudness(item[0]) for item in (original, smart)]
    for key, (audio, data), level in zip(
        ("original", "smart"), (original, smart), levels, strict=True
    ):
        gain = headroom * 10 ** ((min(levels) - level) / 20)
        audio *= gain
        data["peaks"] = [
            np.rint(np.array(row) * gain).astype(int).tolist() for row in data["peaks"]
        ]
        checkpoint()
        sf.write(directory / f"{key}.wav", audio, RATE, subtype="PCM_16")
        result[key] = data
    return result
