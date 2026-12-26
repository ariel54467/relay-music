"""Experimental, confidence-weighted comparisons of actual cue windows."""

from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate, pairwise
from math import exp, log, log2, sqrt
from statistics import median

import numpy as np

from ..audio.analysis import Section
from ..audio.cues import Candidate
from ..audio.local import Window
from .score import Score, harmony, tempo


@dataclass(frozen=True)
class AdaptiveWeights:
    rhythm: float = 0.20
    phrase: float = 0.20
    vocal: float = 0.15
    harmony: float = 0.15
    energy: float = 0.10
    frequency: float = 0.08
    timbre: float = 0.05
    loudness: float = 0.04
    emotion: float = 0.03

    def __post_init__(self):
        values = vars(self).values()
        if min(values) < 0 or not 0 < sum(values) < float("inf"):
            raise ValueError("Use finite nonnegative weights with a positive total.")


DEFAULT_ADAPTIVE_WEIGHTS = AdaptiveWeights()


def _pulse(s: Section, start: float, stop: float):
    """Estimate local period and reliability from actual supported tracker times."""
    times = s.observed[bisect_left(s.observed, start - 0.04) : bisect_left(s.observed, stop - 0.04)]
    trust = min(s.tempo_confidence, s.phase_confidence)
    if len(times) < 5:
        return s.bpm, trust * (0.5 if s.observed else 1)
    gaps = [y - x for x, y in pairwise(times)]
    typical = median(gaps)
    indices = list(accumulate((max(1, round(g / typical)) for g in gaps), initial=0))
    period = (times[-1] - times[0]) / indices[-1]
    residual = median(abs(t - times[0] - i * period) for i, t in zip(indices, times, strict=True))
    return 60 / period, trust * exp(-residual / 0.065)


def _chords(left, right):
    """Compare time-aligned pitch mass and cross-chord semitones and tritones."""
    a = np.array([f.chroma for f in left])
    b = np.array([f.chroma for f in right])
    overlap = np.minimum(a, b).sum(axis=1)
    tension = np.roll(b, 1, axis=1) + np.roll(b, -1, axis=1) + 0.5 * np.roll(b, 6, axis=1)
    dissonance = (a * tension).sum(axis=1)
    return float(np.mean(overlap * (1 - dissonance)))


def _annotations(left, right, name: str):
    """Only use explicit, independently supplied [0, 1] annotations."""
    pairs = []
    for x, y in zip(left, right, strict=True):
        a, b = getattr(x, name), getattr(y, name)
        conf = min(getattr(x, name + "_confidence"), getattr(y, name + "_confidence"))
        if a is None or b is None or not (0 <= a <= 1 and 0 <= b <= 1 and 0 < conf <= 1):
            continue
        pairs.append((a * b if name == "vocal" else abs(a - b), conf))
    if not pairs:
        return None, 0.0, 0.0
    mass = sum(conf for _, conf in pairs)
    penalty = sum(d * conf for d, conf in pairs) / mass
    severe = sum(d >= 0.64 and conf >= 0.8 for d, conf in pairs) / len(left)
    return 1 - penalty, mass / len(left), severe


@dataclass(frozen=True)
class Comparison:
    energy: float
    loudness: float | None
    timbre: float
    harmonic: float | None
    vocal: float | None
    vocal_confidence: float
    collision: float
    emotion: float | None
    emotion_confidence: float


@lru_cache(maxsize=16)
def _compare(x: Window, y: Window) -> Comparison:
    # Reuse comparison across tempo targets and techniques. Normalize each
    # source trajectory separately so different source spans align in time.
    length = max(len(x.frames), len(y.frames))
    progress = (np.arange(length) + 0.5) / length
    i, j = x.boundaries.searchsorted(progress), y.boundaries.searchsorted(progress)
    left = [x.frames[k] for k in i]
    right = [y.frames[k] for k in j]
    level = float(np.mean(abs(x.rms_db[i] - y.rms_db[j])))
    density = abs(log2((1 + x.density) / (1 + y.density)))
    energy = exp(-(level / 6 + density) / 2)
    loudness = None
    if x.short_term is not None and y.short_term is not None:
        a = x.short_term[(progress * len(x.short_term)).astype(int)]
        b = y.short_term[(progress * len(y.short_term)).astype(int)]
        loudness = exp(-float(np.mean(abs(a - b))) / 6)
    brightness = abs(log2(max(1, x.centroid) / max(1, y.centroid)))
    texture = sqrt(float(np.mean((x.mfcc - y.mfcc) ** 2))) / 20
    key = harmony(x.key, y.key)
    harmonic = 0.55 * key + 0.45 * _chords(left, right) if key is not None else None
    vocal, vc, collision = _annotations(left, right, "vocal")
    emotion, ec, _ = _annotations(left, right, "emotion")
    return Comparison(
        energy,
        loudness,
        exp(-(brightness + texture) / 2),
        harmonic,
        vocal,
        vc,
        collision,
        emotion,
        ec,
    )


def _window(s: Section, start: float, stop: float):
    if s.features is None:
        return None
    return s.features.window(start - s.offset, stop - s.offset)


def evaluate(
    a: Section,
    b: Section,
    cue: Candidate,
    technique: str,
    rate_a: float,
    rate_b: float,
    weights: AdaptiveWeights = DEFAULT_ADAPTIVE_WEIGHTS,
) -> Score:
    cut = technique == "cut"
    synced = technique in {"beat", "phrase", "bass", "eq"} or (
        technique == "dj" and cue.support is not None
    )
    start = cue.end - 1 if cut else cue.exit
    stop = cue.entry + (1 if cut else cue.incoming_span)
    seconds = min(cue.end - start, stop - cue.entry)
    x, y = _window(a, start, cue.end), _window(b, cue.entry, stop)
    values: dict[str, float | None] = dict.fromkeys(vars(weights))
    confidence = dict.fromkeys(values, 0.0)
    inapplicable = set()
    conflicts = []
    bands = []
    keys = []
    change = None
    if not synced:
        inapplicable.add("phrase")
    if cut:
        inapplicable.update(("vocal", "frequency"))

    if tempo(a, b) is not None:
        bpm_a, trust_a = _pulse(a, start, cue.end)
        bpm_b, trust_b = _pulse(b, cue.entry, stop)
        difference = abs(log((bpm_a * rate_a) / (bpm_b * rate_b)))
        values["rhythm"] = exp(-difference / 0.06) * (
            cue.support if synced and cue.support is not None else 1
        )
        confidence["rhythm"] = min(trust_a, trust_b)

    if x and y:
        pair = _compare(x, y)
        trust = min(x.confidence, y.confidence)
        values.update(energy=pair.energy, timbre=pair.timbre, loudness=pair.loudness)
        confidence.update(energy=trust, timbre=trust, loudness=trust * min(1, seconds / 3))
        values["emotion"], confidence["emotion"] = pair.emotion, pair.emotion_confidence
        if not cut:
            values["vocal"], confidence["vocal"] = pair.vocal, pair.vocal_confidence
            if seconds * pair.collision >= 0.5:
                conflicts.append("Simultaneous high-confidence vocal activity")
        for w in (x, y):
            keys.append({"name": w.key.name, "confidence": w.key.confidence} if w.key else None)
            bass, low_mid, mid, high = w.bands
            bands.append([bass, low_mid + mid, high])
        if x.key and y.key:
            values["harmony"] = pair.harmonic
            confidence["harmony"] = min(trust, x.key.confidence, y.key.confidence)
        if not cut:
            # Expected risk reduction only in the band affected by the chosen filter.
            bass = min(x.bands[0], y.bands[0])
            low_mid = min(x.bands[1], y.bands[1])
            if technique == "dj":
                # Bass is shared for at most 1 beat (1/8 at two bars).
                bass *= 0.125
                low_mid *= 0.7 if synced else 0.32
            elif technique == "bass":
                bass *= 10 ** (-12 / 20)
            elif technique == "eq":
                bass *= 10 ** (-5 / 20)
                low_mid *= 10 ** (-5 / 20)
            elif technique == "ambient" and max(x.density, y.density) < 1:
                # A linear fade limits the midpoint sum of sustained tones.
                bass *= 0.5
                low_mid *= 0.5
            values["frequency"] = 1 - 0.75 * bass - 0.55 * low_mid
            confidence["frequency"] = trust
        if x.start_change is not None and y.end_change is not None:
            change = min(x.start_change, y.end_change)

    if synced and cue.support is not None and values["rhythm"] is not None:
        # Bar alignment provides partial evidence even without structural novelty.
        # Smooth endpoints protect pronounced changes at the two blend edges.
        strength = (change or 0) * (0.4 if technique == "phrase" else 0.3)
        values["phrase"] = cue.support * (0.6 + strength)
        confidence["phrase"] = min(a.bar_confidence, b.bar_confidence, confidence["rhythm"])

    status = {}
    for name, value in values.items():
        if value is None:
            confidence[name] = 0.0
            status[name] = "inapplicable" if name in inapplicable else "missing"
        else:
            values[name] = min(1.0, max(0.0, value))
            status[name] = "low" if confidence[name] < 0.6 else "measured"
    weight = vars(weights)
    applicable = sum(w for name, w in weight.items() if name not in inapplicable)
    observed = sum(w for name, w in weight.items() if values[name] is not None)
    coverage = observed / applicable if applicable else 0.0
    # Preserve a common denominator across techniques. Losing evidence at a
    # cut must never inflate its score by renormalizing the remaining terms.
    raw = sum(w * confidence[name] * (values[name] or 0.0) for name, w in weight.items())
    edit = exp(-(cue.skipped_out + cue.skipped_in) / 20)
    modification = max(abs(rate_a - 1), abs(rate_b - 1))
    stretch = min(1, 40 * modification**2)
    processing = {"bass": 0.025, "eq": 0.012, "phrase": 0.005, "ambient": 0.005}.get(technique, 0)
    penalties = {"stretch": stretch, "processing": processing, "content": 1 - edit}
    adjusted = raw / sum(weight.values()) * edit * (1 - stretch) * (1 - processing)
    return Score(
        min(100, adjusted * 100),
        values,
        coverage,
        edit,
        "2",
        confidence,
        status,
        penalties,
        bands,
        conflicts,
        change,
        keys,
    )
