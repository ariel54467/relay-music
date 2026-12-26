"""Explainable heuristic scores for one directed pair. Never authorizes a stretch."""

from dataclasses import dataclass, field, replace
from math import exp, isfinite, log, log10, sqrt

from ..audio.analysis import Analysis, Section
from ..audio.cues import Candidate, candidates, eligible
from ..audio.features import ANALYSIS_RATE, FRAME, Key


@dataclass(frozen=True)
class Weights:
    tempo: float = 0.30
    harmony: float = 0.25
    energy: float = 0.15
    phrase: float = 0.20
    timbre: float = 0.10

    def __post_init__(self):
        values = vars(self).values()
        if min(values) < 0 or not 0 < sum(values) < float("inf"):
            raise ValueError("Use finite nonnegative weights with a positive total.")


DEFAULT_WEIGHTS = Weights()


@dataclass(frozen=True)
class Score:
    heuristic_out_of_100: float
    components: dict[str, float | None]
    coverage: float
    edit_factor: float
    version: str = "1"
    confidence: dict[str, float] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)
    penalties: dict[str, float] = field(default_factory=dict)
    bands: list[list[float]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    structural: float | None = None
    local_keys: list[dict[str, str | float] | None] = field(default_factory=list)


def harmony(a: Key | None, b: Key | None) -> float | None:
    if a is None or b is None:
        return None
    distance = (b.tonic - a.tonic) % 12
    if a.mode == b.mode:
        if distance == 0:
            return 1.0
        if distance in (5, 7):
            return 0.8
    elif distance == (9 if a.mode == "major" else 3):
        return 0.9
    return 0.2


def tempo(a: Section, b: Section) -> float | None:
    for s in (a, b):
        if (
            not s.bpm
            or not isfinite(s.bpm)
            or s.bpm <= 0
            or s.ambiguous
            or s.tempo_confidence < 0.85
        ):
            return None
    ratio = max(a.bpm, b.bpm) / min(a.bpm, b.bpm)
    if 1.9 <= ratio <= 2.1:
        return None
    return exp(-log(ratio) / 0.06)


def local_rms(s: Section, start: float, stop: float) -> float | None:
    if s.features is None:
        return None
    first = round((start - s.offset) * ANALYSIS_RATE / FRAME)
    last = round((stop - s.offset) * ANALYSIS_RATE / FRAME)
    # A manual fade can cross the edge of the analyzed 30-second window.
    if first < 0 or last > len(s.features.rms):
        return None
    samples = s.features.rms[first:last]
    return sqrt(sum(x * x for x in samples) / len(samples)) if samples else None


def energy(a: Section, b: Section, cue: Candidate) -> float | None:
    x, y = a.features, b.features
    if not x or not y or x.loudness_lufs is None or y.loudness_lufs is None:
        return None
    left = local_rms(a, cue.exit, cue.end)
    right = local_rms(b, cue.entry, cue.entry + cue.incoming_span)
    if not left or not right:
        return None
    level = abs(x.loudness_lufs - y.loudness_lufs) / 6
    density = abs(log((1 + x.onset_density) / (1 + y.onset_density))) / log(2)
    power = abs(20 * log10(left / right)) / 6
    return exp(-(level + density + power) / 3)


def timbre(a: Section, b: Section) -> float | None:
    x, y = a.features, b.features
    if not x or not y or min(x.centroid_hz, y.centroid_hz) <= 0:
        return None
    if not x.mfcc or len(x.mfcc) != len(y.mfcc):
        return None
    brightness = abs(log(x.centroid_hz / y.centroid_hz)) / log(2)
    delta = sum((i - j) ** 2 for i, j in zip(x.mfcc, y.mfcc, strict=True))
    return exp(-(brightness + sqrt(delta / len(x.mfcc)) / 20) / 2)


def score_cue(a: Section, b: Section, cue: Candidate, weights: Weights = DEFAULT_WEIGHTS) -> Score:
    """Compare source features. Missing evidence stays distinct from a mismatch."""
    beat = tempo(a, b)
    phrase = None
    if cue.support is not None and beat is not None:
        confidence = min(a.phase_confidence, b.phase_confidence, a.bar_confidence, b.bar_confidence)
        phrase = confidence * cue.support / (1 + cue.sustain / 0.01)
    components = {
        "tempo": beat,
        "harmony": harmony(a.features.key, b.features.key) if a.features and b.features else None,
        "energy": energy(a, b, cue),
        "phrase": phrase,
        "timbre": timbre(a, b),
    }
    available = {k: v for k, v in components.items() if v is not None}
    mass = sum(getattr(weights, k) for k in available)
    coverage = mass / sum(vars(weights).values())
    mean = sum(v * getattr(weights, k) / mass for k, v in available.items()) if mass else 0
    edit = exp(-(cue.skipped_out + cue.skipped_in) / 20)
    return Score(min(100.0, 100 * mean * coverage * edit), components, coverage, edit)


def score_edge(
    a: Analysis,
    b: Analysis,
    length_a: float,
    length_b: float,
    *,
    end: float | None = None,
    entry: float | None = None,
    weights: Weights = DEFAULT_WEIGHTS,
) -> tuple[Candidate, Score] | None:
    """Rank only pairs eligible under the protected boundaries or explicit edits."""
    options = [c for c in candidates(a, b, length_a, length_b) if eligible(c, b, end, entry)]
    scores = {c: score_cue(a.outro, b.intro, c, weights) for c in options}
    options.sort(key=lambda c: -scores[c].heuristic_out_of_100)
    if not options:
        return None
    chosen = options[0]
    # The editor can round a beat-aligned suggestion. Score the exact times rendered.
    stop = chosen.end if end is None else end
    start = chosen.entry if entry is None else entry
    if (stop, start) == (chosen.end, chosen.entry):
        return chosen, scores[chosen]
    edited = replace(
        chosen,
        end=stop,
        entry=start,
        skipped_out=max(0, a.end - stop),
        skipped_in=max(0, start - b.start),
    )
    return edited, score_cue(a.outro, b.intro, edited, weights)
