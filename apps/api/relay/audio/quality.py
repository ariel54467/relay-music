"""Conservative checks on adaptive PCM and the rendered layers before summation."""

import numpy as np
from scipy.fft import rfft

from . import RATE


def _errors(audio, count):
    """Find independent transient attacks, then measure offsets from the requested pulse."""
    hop = round(RATE * 0.004)
    diff = np.abs(np.diff(audio, axis=0)).max(axis=1)
    envelope = np.maximum.reduceat(diff, np.arange(0, len(diff), hop))
    history = np.pad(envelope, (5, 0))
    prior = np.maximum.reduce([history[j : j + len(envelope)] for j in range(4)])
    rise = envelope - prior
    rise[(rise < 0.5 * prior) | (rise < 0.02 * envelope.max())] = 0
    step = len(audio) / count
    radius = min(0.14 * RATE, 0.4 * step)
    errors = np.full(count, np.nan)
    for i in range(count):
        start = max(0, round((i * step - radius) / hop))
        window = rise[start : round((i * step + radius) / hop)]
        if window.size and window.max() > 0:
            errors[i] = ((start + window.argmax()) * hop - i * step) * 1000 / RATE
    return errors


def _rhythm(mix, layers, count):
    errors = [_errors(y, count) for y in (mix, *layers)]
    if any(np.isfinite(e).sum() < 0.625 * count for e in errors):
        raise ValueError("Too few distinct rendered attacks to verify beat matching.")
    common = np.isfinite(errors[1]) & np.isfinite(errors[2])
    if common.sum() < count / 2:
        raise ValueError("Too few shared attacks to verify layer alignment.")
    skew = np.median(abs(errors[1][common] - errors[2][common]))
    missed = max(int((~np.isfinite(e) | (abs(e) > 60)).sum()) for e in errors)
    median = max(np.nanmedian(abs(e)) for e in errors)
    drift = []
    for row in errors:
        hits = row[np.isfinite(row)]
        width = max(2, len(hits) // 4)
        drift.append(abs(np.median(hits[-width:]) - np.median(hits[:width])))
    if median > 35 or skew > 40 or max(drift) > 45 or missed > count * 0.375:
        raise ValueError("Rendered attacks are misaligned or drifting.")
    return {
        "beat_median_ms": float(np.nanmedian(abs(errors[0]))),
        "layer_skew_ms": float(skew),
        "drift_ms": float(max(drift)),
        "missed_beats_max": missed,
    }


def _power(audio, positions):
    """Stereo power in 200 ms Hann windows, at most 96 per overlap."""
    length = RATE // 5
    frames = np.stack([audio[i : i + length] for i in positions])
    frames *= np.hanning(length).astype(np.float32)[None, :, None]
    return (abs(rfft(frames, axis=1)) ** 2).sum(axis=2)


def _spectrum(layers):
    n = len(layers[0])
    indices = np.linspace(0, n - RATE // 5, min(96, n // (RATE // 5)), dtype=int)
    a, b = (_power(y, indices) for y in layers)
    # Simultaneous low tones roughly 10–25 Hz apart with similar power.
    level_a, level_b = a.sum(axis=1), b.sum(axis=1)
    denominator = np.maximum(level_a, level_b) + 1e-12
    shared = np.minimum(a, b).sum(axis=1) / denominator
    low_a, low_b = a[:, 6:31], b[:, 6:31]
    delta = abs(low_a.argmax(axis=1) - low_b.argmax(axis=1))
    clashes = (
        (np.minimum(low_a.sum(axis=1), low_b.sum(axis=1)) > 0.35 * denominator)
        & (delta >= 2)
        & (delta <= 5)
    )
    if len(indices) >= 4 and clashes.mean() > 0.25:
        raise ValueError("Sustained competing bass tones in the rendered layers.")
    return {
        "bass_conflict_fraction": float(clashes.mean()),
        "spectral_overlap": float(shared.mean()),
    }


def _pitch(source, y):
    """Only compare isolated, stable peaks. A changing or diffuse spectrum abstains."""
    if len(y) < RATE or len(source) < RATE:
        return None
    centers = np.linspace(0.15, 0.85, 12)
    peaks = []
    valid = np.ones(len(centers), bool)
    for audio in (source, y):
        power = _power(audio, (centers * len(audio)).astype(int) - RATE // 10)
        idx = power.argmax(axis=1)
        valid &= (idx >= 25) & (power.max(axis=1) > 0.45 * power.sum(axis=1))
        # Three-bin interpolation around an isolated peak at 5 Hz FFT spacing.
        idx = idx.clip(1, power.shape[1] - 2)
        rows = np.arange(len(idx))
        a, b, c = (np.sqrt(power[rows, idx + shift]) for shift in (-1, 0, 1))
        peaks.append(idx + 0.5 * (c - a) / np.maximum(2 * b - a - c, 1e-9))
    if valid.sum() < 4:
        return None
    original, warped = (p[valid] for p in peaks)
    if max(np.ptp(original), np.ptp(warped)) > 1:
        return None
    return float(np.median(abs(1200 * np.log2(warped / original))))


def _stereo(audio):
    left, right = audio.T
    total = np.mean(left**2) + np.mean(right**2)
    if total < 1e-10:
        return None
    return np.array([np.mean(left**2) / total, np.mean((left - right) ** 2) / (2 * total)])


def _levels(audio, start, stop):
    peak = float(np.max(abs(audio)))
    if not np.isfinite(peak) or peak >= 0.9999:
        raise ValueError("Clipped or invalid output samples.")
    jump = 0
    for i in (start, stop):
        change = abs(audio[i] - audio[i - 1]).max()
        nearby = np.diff(audio[i - RATE // 50 : i + RATE // 50], axis=0)
        if change > max(0.25, 4 * np.quantile(abs(nearby), 0.995)):
            raise ValueError("Discontinuity at a rendered transition boundary.")
        jump = max(jump, float(change))
    sample = audio[start - RATE // 2 : stop + RATE // 2]
    width = RATE // 20
    power = np.mean(sample[: len(sample) // width * width].reshape(-1, width, 2) ** 2, axis=(1, 2))
    live = np.flatnonzero(np.r_[True, power > 1e-8, True])
    silence = float((np.diff(live).max() - 1) * width / RATE)
    levels = 10 * np.log10(np.convolve(power, np.ones(8) / 8, mode="valid") + 1e-12)
    step = float(abs(np.diff(levels, n=1)).max())
    if silence > 0.55:
        raise ValueError("A silent gap crosses the transition.")
    if step > 24:
        raise ValueError("Abrupt level change across the transition.")
    return {
        "peak": peak,
        "boundary_jump": jump,
        "silence_seconds": silence,
        "rms_step_db": step,
    }


def _post_mix_level(audio, stop):
    """Check stereo PCM on both sides of the handover after EQ and mastering."""
    width = min(2 * RATE, stop, len(audio) - stop)
    if width < RATE // 2:
        return None
    before = float(np.mean(np.square(audio[stop - width : stop], dtype=np.float64)))
    after = float(np.mean(np.square(audio[stop : stop + width], dtype=np.float64)))
    if before <= 1e-8:
        return None
    change = float(10 * np.log10(max(1e-12, after) / before))
    if change < -24:
        raise ValueError("Incoming audio drops more than 24 dB immediately after the mix.")
    return change


def measure(audio, start, plan, layers):
    """Inspect decoded final PCM. Each layer includes source, warped and faded audio."""
    n = round(plan.overlap * RATE)
    metrics = {
        "beat_median_ms": None,
        "layer_skew_ms": None,
        "drift_ms": None,
        "missed_beats_max": None,
        "bass_conflict_fraction": None,
        "spectral_overlap": None,
        "vocal_conflict": None,
        "pitch_error_cents": None,
        "stereo_change": None,
        "max_stretch": max(abs(plan.rate_a - 1), abs(plan.rate_b - 1)),
        **_levels(audio, start, start + n),
    }
    if plan.auto_dj:
        metrics["post_mix_level_db"] = _post_mix_level(audio, start + n)
    if not n:
        return metrics
    if plan.tempo:
        metrics.update(_rhythm(audio[start : start + n], [x[1] for x in layers], plan.bars * 4))
    if n >= RATE // 5:
        metrics.update(_spectrum([x[2] for x in layers]))
    pitch, stereo = [], []
    for source, y, _ in layers:
        before, after = _stereo(source), _stereo(y)
        if before is not None and after is not None:
            stereo.append(float(np.max(abs(after - before))))
        error = _pitch(source, y)
        if error is not None:
            pitch.append(error)
    if stereo and max(stereo) > 0.2:
        raise ValueError("Excessive change in channel balance or stereo width.")
    if pitch and max(pitch) > 30:
        raise ValueError("Stable tonal peak shifted after processing.")
    metrics.update(
        pitch_error_cents=max(pitch, default=None), stereo_change=max(stereo, default=None)
    )
    return metrics
