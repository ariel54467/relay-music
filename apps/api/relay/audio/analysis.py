from dataclasses import dataclass

import librosa
import numpy as np
import soxr
from scipy.stats import theilslopes

from . import RATE

ANALYSIS_RATE = RATE // 2
HOP = 128


@dataclass(frozen=True)
class Section:
    bpm: float | None
    beats: list[float]
    bars: list[float]
    tempo_confidence: float = 0
    phase_confidence: float = 0
    bar_confidence: float = 0


@dataclass(frozen=True)
class Analysis:
    intro: Section
    outro: Section
    start: float
    end: float
    version: str = "1"


def section(y: np.ndarray, offset: float) -> Section:
    empty = Section(None, [], [])
    if np.max(np.abs(y)) < 0.0001:
        return empty
    strength = librosa.onset.onset_strength(y=y, sr=ANALYSIS_RATE, hop_length=HOP)
    _, positions = librosa.beat.beat_track(
        onset_envelope=strength, sr=ANALYSIS_RATE, hop_length=HOP, trim=False
    )
    # Reject extrapolated tracker ticks with no onset support.
    peaks = np.array([strength[max(0, i - 2) : i + 3].max() for i in positions])
    if not len(peaks) or not peaks.max():
        return empty
    times = positions[peaks > 0.07 * peaks.max()] * HOP / ANALYSIS_RATE
    if len(times) < 9:
        return empty
    gaps = np.diff(times)
    period = np.median(gaps)
    indices = np.r_[0, np.cumsum(np.maximum(1, np.rint(gaps / period)))]
    slope, intercept, *_ = theilslopes(times, indices)
    if not 0.27 < slope < 1.05:
        return empty
    regular = np.mean(np.abs(gaps - slope) < 0.042)
    residual = times - (intercept + indices * slope)
    phase = max(0, 1 - np.median(abs(residual)) / 0.055)
    # Centered onset frames peak just after the physical attack.
    origin = intercept - 1.5 * HOP / ANALYSIS_RATE
    grid = origin + np.arange(-4, int(len(y) / ANALYSIS_RATE / slope) + 5) * slope
    grid = grid[(grid >= -0.025) & (grid < len(y) / ANALYSIS_RATE - 0.045)]
    grid = np.maximum(0, grid)
    power = np.square(y)
    accents = np.array(
        [
            power[
                max(0, round((t - 0.008) * ANALYSIS_RATE)) : round((t + 0.095) * ANALYSIS_RATE)
            ].mean()
            for t in grid
        ]
    )
    # Test all four possible downbeats, even when the first onset is a pickup.
    levels = [np.median(accents[j::4]) for j in range(4)]
    winner = int(np.argmax(levels))
    margin = (levels[winner] - sorted(levels)[-2]) / max(1e-9, levels[winner])
    beats = (grid + offset).tolist()
    return Section(
        float(60 / slope), beats, beats[winner::4], float(regular), float(phase), float(margin)
    )


def analyze(stereo: np.ndarray) -> Analysis:
    mono = soxr.resample(stereo.mean(axis=1), RATE, ANALYSIS_RATE)
    limit = 30 * ANALYSIS_RATE
    audible = np.flatnonzero(np.max(np.abs(stereo), axis=1) > 0.0001)
    return Analysis(
        section(mono[:limit], 0),
        section(mono[-limit:], max(0, len(mono) - limit) / ANALYSIS_RATE),
        float(audible[0] / RATE),
        float((audible[-1] + 1) / RATE),
    )
