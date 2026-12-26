from dataclasses import dataclass, field

import librosa
import numpy as np
import soxr
from scipy.signal import butter, sosfilt
from scipy.stats import theilslopes

from . import RATE
from .features import ANALYSIS_RATE, MIN_ATTACK, Features, extract

HOP = 128
ANALYSIS_VERSION = "6"
ADAPTIVE_WINDOW = 72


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
    observed: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class Analysis:
    intro: Section
    outro: Section
    start: float
    end: float
    version: str = ANALYSIS_VERSION
    adaptive_intro: Section | None = None
    adaptive_outro: Section | None = None
    middle: Section | None = None


def _bass_clock(y, times, slope, intercept):
    """Rescue a stable offbeat tracker only when recurring kicks mark a clear bar."""
    if len(times) < 24:
        return None
    low = sosfilt(butter(3, 155, fs=ANALYSIS_RATE, output="sos"), y)
    energy = np.r_[0, np.cumsum(low * low)]
    width = round(0.045 * ANALYSIS_RATE)
    shifts = np.arange(-slope / 2, slope / 2, HOP / ANALYSIS_RATE)
    ticks = intercept + slope * np.arange(int((len(y) / ANALYSIS_RATE - intercept) / slope))
    if len(ticks) < 24:
        return None
    pos = np.rint((ticks[None, :] + shifts[:, None]) * ANALYSIS_RATE).astype(int)
    pos = np.clip(pos, width, len(y) - width)
    rise = (energy[pos + width] - 2 * energy[pos] + energy[pos - width]) / width
    profile = np.median(rise, axis=1)
    best = profile.argmax()
    if abs(shifts[best]) < 0.1 or profile[best] < max(1e-5, 3 * profile[abs(shifts) < 0.06].max()):
        return None
    levels = sorted(np.median(rise[best, j::4]) for j in range(4))
    if levels[-1] < 1.4 * levels[-2]:
        return None
    local = np.flatnonzero(abs(shifts - shifts[best]) <= 0.035)
    peaks = local[rise[local].argmax(axis=0)]
    valid = rise[peaks, np.arange(len(ticks))] >= 0.2 * profile[best]
    if valid.mean() < 0.85:
        return None
    # The causal filter delays low-frequency attacks by a few milliseconds.
    return (ticks + shifts[peaks] - 0.004)[valid]


def section(y: np.ndarray, offset: float, *, local: bool = True) -> Section:
    if not len(y) or np.max(np.abs(y)) < 0.0001:
        return Section(None, [], [], offset=offset)
    strength = librosa.onset.onset_strength(y=y, sr=ANALYSIS_RATE, hop_length=HOP)
    features = extract(y, strength, HOP, local=local)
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
    kicks = _bass_clock(y, times, slope, origin)
    if kicks is not None:
        times = kicks
        indices = np.rint((times - times[0]) / slope)
        slope, origin, *_ = theilslopes(times, indices)
        phase = max(0, 1 - np.quantile(abs(times - origin - indices * slope), 0.8) / 0.065)
        missing = int(indices[-1] + 1 - len(indices))
        coverage = len(indices) / (len(indices) + missing)
    observed = times if kicks is not None else times - 1.5 * HOP / ANALYSIS_RATE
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
        (observed + offset).tolist(),
    )


def analyze(stereo: np.ndarray) -> Analysis:
    mono = soxr.resample(stereo.mean(axis=1), RATE, ANALYSIS_RATE)
    limit = 30 * ANALYSIS_RATE
    audible = np.max(np.abs(stereo), axis=1) > 0.0001
    if not audible.any():
        raise ValueError("This track is silent. Choose a file with audible music.")
    # Keep the legacy 30-second tempo fit and spectral means intact. Longer
    # windows are needed for 64 supported beats even at 120 BPM.
    intro = section(mono[:limit], 0, local=len(mono) <= limit)
    outro = intro
    adaptive_intro = adaptive_outro = None
    if len(mono) > limit:
        outro = section(mono[-limit:], (len(mono) - limit) / ANALYSIS_RATE, local=False)
        extended = ADAPTIVE_WINDOW * ANALYSIS_RATE
        adaptive_intro = section(mono[:extended], 0)
        adaptive_outro = (
            adaptive_intro
            if len(mono) <= extended
            else section(mono[-extended:], (len(mono) - extended) / ANALYSIS_RATE)
        )
    start = float(np.argmax(audible) / RATE)
    end = float((len(audible) - np.argmax(audible[::-1])) / RATE)
    middle = None
    if len(mono) > ADAPTIVE_WINDOW * ANALYSIS_RATE:
        center = round((start + 0.62 * (end - start)) * ANALYSIS_RATE)
        lo = min(max(0, center - extended // 2), len(mono) - extended)
        middle = section(mono[lo : lo + extended], lo / ANALYSIS_RATE)
    return Analysis(
        intro,
        outro,
        start,
        end,
        adaptive_intro=adaptive_intro,
        adaptive_outro=adaptive_outro,
        middle=middle,
    )
