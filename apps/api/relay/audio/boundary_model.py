"""Local section-boundary classifier. No audio, ratings or executable model files."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.special import expit

VERSION = "sections-2"
MODEL_SHARE = 0.45
PATH = Path(__file__).with_name("sections.json")
WIDTHS = (2, 4, 12)  # Half-second frames per side.
NAMES = [
    f"{name}_{w}"
    for w in WIDTHS
    for name in ("level", "spectrum", "pitch", "timbre", "centroid", "attacks")
]


def describe(frames, index):
    """Use only local acoustic differences. No track ID, cue time or heuristic score."""
    if index < max(WIDTHS) or index + max(WIDTHS) > len(frames):
        return None
    rows = frames[index - max(WIDTHS) : index + max(WIDTHS)]
    x = np.asarray(
        [
            (
                np.log(max(f.rms, 1e-6)),
                *f.bands,
                *f.chroma,
                *f.mfcc,
                np.log(max(f.centroid_hz, 1)),
                f.attacks,
            )
            for f in rows
        ]
    )
    if x.shape != (24, 31) or not np.isfinite(x).all():
        return None
    result = []
    for w in WIDTHS:
        left, right = rows[12 - w : 12], rows[12 : 12 + w]
        if min(sum(f.confidence for f in part) for part in (left, right)) < w / 2:
            return None
        delta = abs(x[12 - w : 12].mean(axis=0) - x[12 : 12 + w].mean(axis=0))
        result.extend(
            (
                delta[0],
                delta[1:5].sum(),
                delta[5:17].sum(),
                np.linalg.norm(delta[17:29]),
                delta[29],
                delta[30],
            )
        )
    return np.asarray(result)


@dataclass(frozen=True)
class Classifier:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float

    def score(self, x):
        standardized = np.clip((x - self.mean) / self.scale, -5, 5)
        return expit(standardized @ self.weights + self.intercept)


def _node(value, depth=0):
    if type(value) in (int, float) and abs(value) <= 100:
        return float(value)
    if depth >= 2 or not isinstance(value, list) or len(value) != 4:
        raise ValueError("Invalid decision tree")
    index, split, left, right = value
    if type(index) is not int or not 0 <= index < len(NAMES):
        raise ValueError("Invalid feature")
    if type(split) not in (int, float) or not np.isfinite(split):
        raise ValueError("Invalid split")
    return index, split, _node(left, depth + 1), _node(right, depth + 1)


@dataclass(frozen=True)
class Boosted:
    trees: tuple
    intercept: float

    def score(self, x):
        # Match sklearn's float32 inputs and double precision thresholds.
        values = np.asarray(x, dtype=np.float32).tolist()
        total = self.intercept
        for node in self.trees:
            while isinstance(node, tuple):
                index, split, left, right = node
                node = left if values[index] <= split else right
            total += node
        return expit(total)


def load(path=PATH):
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        if body["version"] != VERSION or body["features"] != NAMES:
            return None
        bias = float(body["intercept"])
        if not np.isfinite(bias):
            return None
        if body["kind"] == "boosted":
            trees = body["trees"]
            if not isinstance(trees, list) or len(trees) != 60:
                return None
            return Boosted(tuple(_node(tree) for tree in trees), bias)
        if body["kind"] != "logistic":
            return None
        arrays = [np.asarray(body[k], dtype=float) for k in ("mean", "scale", "weights")]
        if any(v.shape != (len(NAMES),) or not np.isfinite(v).all() for v in arrays):
            return None
        if min(arrays[1]) < 1e-8 or max(abs(arrays[2])) > 100:
            return None
        return Classifier(*arrays, bias)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None


MODEL = load()


def combine(change, learned):
    if learned is None:
        return change
    return (1 - MODEL_SHARE) * change + MODEL_SHARE * learned


def predict(frames, index):
    if MODEL is None:
        return None
    vector = describe(frames, index)
    return float(MODEL.score(vector)) if vector is not None else None
