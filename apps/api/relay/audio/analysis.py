from dataclasses import dataclass, field

import librosa
import numpy as np
import soxr
from scipy.stats import theilslopes

from . import RATE
from .features import ANALYSIS_RATE, MIN_ATTACK, Features, extract

HOP = 128
ANALYSIS_VERSION = "3"


@dataclass(frozen=True)
class Section:
    bpm: float | None
    beats: list[float]
    bars: list[float]
    tempo_confidence: float = 0
    phase_confidence: float = 0
    bar_confidence: float = 0
    missing: int = 0
    supported: list[bool] = field(default_factory=list)
    sustain: list[float] = field(default_factory=list)
    ambiguous: bool = False
    features: Features | None = None
    offset: float = 0.0


@dataclass(frozen=True)
class Analysis:
    intro: Section
    outro: Section
    start: float
    end: float
    version: str = ANALYSIS_VERSION


def section(y: np.ndarray, offset: float) -> Section:
    if not len(y) or np.max(np.abs(y)) < 0.0001:
        return Section(None, [], [], offset=offset)
    strength = librosa.onset.onset_strength(y=y, sr=ANALYSIS_RATE, hop_length=HOP)
    features = extract(y, strength, HOP)
    empty = Section(None, [], [], features=features, offset=offset)
    _, positions = librosa.beat.beat_track(
        onset_envelope=strength, sr=ANALYSIS_RATE, hop_length=HOP, trim=False
    )
    # Reject extrapolated tracker ticks with no onset support.
    peaks = np.array([strength[max(0, i - 2) : i + 3].max() for i in positions])
    if np.count_nonzero(peaks >= MIN_ATTACK) < 9:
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
    phase = max(0, 1 - np.quantile(abs(residual), 0.8) / 0.065)
    missing = int(indices[-1] + 1 - len(indices))
    coverage = len(indices) / (len(indices) + missing)
    # Centered onset frames peak just after the physical attack.
    origin = intercept - 1.5 * HOP / ANALYSIS_RATE
    grid = origin + np.arange(-4, int(len(y) / ANALYSIS_RATE / slope) + 5) * slope
    grid = grid[(grid >= -0.025) & (grid < len(y) / ANALYSIS_RATE - 0.045)]
    grid = np.maximum(0, grid)
    if len(grid) < 9:
        return empty
    supported = np.min(abs(grid[:, None] - times), axis=1) < 0.055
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
    # A very weak alternating pulse or a stronger midpoint than beat can indicate
    # that the tracker chose a subdivision. Do not automatically fold the tempo.
    alternating = [np.median(accents[j::2]) for j in range(2)]
    midpoints = grid[:-1] + slope / 2
    middle = np.median(
        [
            power[round(t * ANALYSIS_RATE) : round((t + 0.085) * ANALYSIS_RATE)].mean()
            for t in midpoints
        ]
    )
    ambiguous = bool(
        min(alternating) < 0.08 * max(alternating) or middle > 1.5 * max(1e-9, np.median(accents))
    )
    # Estimate sustained material from the energy after each attack.
    sustain = []
    for t in grid:
        lo = round((t + 0.1) * ANALYSIS_RATE)
        hi = min(len(y), round((t + 0.9 * slope) * ANALYSIS_RATE))
        sustain.append(float(np.sqrt(np.mean(power[lo:hi]))) if hi > lo else 0.0)
    beats = (grid + offset).tolist()
    return Section(
        float(60 / slope),
        beats,
        beats[winner::4],
        float(regular * coverage),
        float(phase),
        float(margin),
        missing,
        supported.tolist(),
        sustain,
        ambiguous,
        features,
        offset,
    )


def analyze(stereo: np.ndarray) -> Analysis:
    mono = soxr.resample(stereo.mean(axis=1), RATE, ANALYSIS_RATE)
    limit = 30 * ANALYSIS_RATE
    audible = np.max(np.abs(stereo), axis=1) > 0.0001
    if not audible.any():
        raise ValueError("This track is silent. Choose a file with audible music.")
    intro = section(mono[:limit], 0)
    outro = (
        intro if len(mono) <= limit else section(mono[-limit:], (len(mono) - limit) / ANALYSIS_RATE)
    )
    return Analysis(
        intro,
        outro,
        float(np.argmax(audible) / RATE),
        float((len(audible) - np.argmax(audible[::-1])) / RATE),
    )
