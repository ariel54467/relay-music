"""Summaries on the source clock. No audio transforms run during pair scoring."""

from dataclasses import dataclass
from math import ceil, floor, log10

import numpy as np

from .features import BIN_SECONDS, Frame, Key, estimate_key


@dataclass(frozen=True, eq=False)
class Window:
    # Compare by identity in the small pair cache. Windows are immutable and
    # the owning Features object already caches by exact source coordinates.
    frames: tuple[Frame, ...]
    boundaries: np.ndarray
    confidence: float
    key: Key | None
    bands: tuple[float, ...]
    centroid: float
    mfcc: np.ndarray
    density: float
    rms_db: np.ndarray
    short_term: np.ndarray | None
    start_change: float | None
    end_change: float | None


def _change(frames: tuple[Frame, ...], index: int, width: int = 4, *, robust=False) -> float | None:
    """Acoustic novelty at a proposed boundary, without inferring section labels."""
    if index < width or index + width > len(frames):
        return None

    def side(bins, start):
        if robust:
            # A centered median removes one-frame accents without shifting
            # a sustained step. Average in dB to keep loud outliers bounded.
            levels = []
            for i in range(start, start + width):
                prev, cur, nxt = (
                    frames[max(i - 1, 0)],
                    frames[i],
                    frames[min(i + 1, len(frames) - 1)],
                )
                rms = sorted((prev.rms, cur.rms, nxt.rms))[1]
                levels.append(20 * log10(max(rms, 1e-6)))
            db = sum(levels) / width
        else:
            power = sum(f.rms**2 for f in bins) / width
            db = 10 * log10(max(power, 1e-12))
        spectrum = np.mean([f.bands for f in bins], axis=0)
        pitches = np.mean([f.chroma for f in bins], axis=0)
        return db, spectrum, pitches

    left, right = frames[index - width : index], frames[index : index + width]
    if min(sum(f.confidence for f in side) for side in (left, right)) < width / 4:
        return None
    p, bands, chroma = side(left, index - width)
    q, other_bands, other_chroma = side(right, index)
    level = min(1, abs(p - q) / (18 if robust else 9))
    spectral = min(1, float(abs(bands - other_bands).sum()))
    pitch = min(1, float(abs(chroma - other_chroma).sum()) / 2)
    return 0.4 * level + 0.4 * spectral + 0.2 * pitch


def summarize(frames: tuple[Frame, ...], seconds: float, start: float, end: float) -> Window | None:
    # A window beyond the measured range cannot borrow evidence from another
    # part of the track. Allow one mono sample of resampling roundoff.
    if not frames or start < -0.00005 or end > seconds + 0.00005 or end <= start:
        return None
    start, end = max(0, start), min(seconds, end)
    first, last = floor(start / BIN_SECONDS), ceil(end / BIN_SECONDS)
    rows = frames[first:last]
    if not rows or end <= start:
        return None
    bounds = np.clip(np.arange(first, last + 1) * BIN_SECONDS, start, end)
    durations = np.diff(bounds)
    mass = durations / (end - start)
    support = mass * [r.confidence for r in rows]
    confidence = float(support.sum())
    if confidence <= 0:
        return None
    active = support / confidence
    power = np.array([r.rms**2 for r in rows])
    energy = mass * power
    bands = (energy @ np.array([r.bands for r in rows])) / max(energy.sum(), 1e-20)
    # A strong kick and the overtones of one bass note can fit a key template
    # surprisingly well. Require midrange evidence and weight bins by its share.
    tonal = active * [r.bands[2] for r in rows]
    chroma = tonal @ np.array([r.chroma for r in rows])
    key = estimate_key(chroma) if tonal.sum() >= 0.02 else None

    # K-weighted short-term level on six consecutive bins. For short blends
    # use just the available overlap, with reduced confidence at scoring time.
    k = np.array([r.k_power for r in rows], dtype=float)
    known = np.isfinite(k)
    short_term = None
    if mass[known].sum() >= 0.5:
        kernel = np.ones(min(6, len(rows)))
        sums = np.convolve(np.nan_to_num(k) * durations, kernel, "valid")
        spans = np.convolve(durations * known, kernel, "valid")
        if spans.min() > 0:
            short_term = -0.691 + 10 * np.log10(np.maximum(sums / spans, 1e-12))
    return Window(
        rows,
        (bounds[1:] - start) / (end - start),
        min(1.0, confidence),
        key,
        tuple(bands.tolist()),
        float(active @ [r.centroid_hz for r in rows]),
        active @ np.array([r.mfcc for r in rows]),
        float(mass @ [r.attacks for r in rows]) / BIN_SECONDS,
        10 * np.log10(np.maximum(power, 1e-12)),
        short_term,
        _change(frames, round(start / BIN_SECONDS)),
        _change(frames, round(end / BIN_SECONDS)),
    )
