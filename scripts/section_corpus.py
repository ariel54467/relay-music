"""Generate independent arrangements with known changes and no-change controls."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import numpy as np
from relay.audio.analysis import section
from relay.audio.boundary_model import describe
from relay.audio.features import ANALYSIS_RATE as SR
from relay.audio.features import BIN_SECONDS

DATA = ROOT / ".relay" / "section-corpus-v3.npz"


def generate(seed, unseen=False):
    rng = np.random.default_rng(seed)
    beat = 60 / rng.uniform(94, 148)
    lead = rng.uniform(0, 0.42)
    count = 24
    boundary = int(rng.integers(12, 20))
    control = seed % 5 == 0
    kind = int(rng.integers(5))
    direction = rng.random() < 0.5
    amount = rng.uniform(0.4, 0.95)
    root = int(rng.integers(36, 55))
    chords = rng.choice([0, 2, 3, 5, 7, -2, -5], 4)
    melody = rng.choice([0, 3, 7, 10, 12, 14], 8)
    out = np.zeros(round((lead + 4 * count * beat) * SR), dtype="float32")
    fill = rng.choice([i for i in range(12, 20) if i != boundary])
    t = np.arange(int(SR * beat)) / SR
    env = np.minimum(1, 100 * t) * np.minimum(1, 50 * (beat - t))
    swing = 0.67 if 5000 <= seed < 5030 else rng.uniform(0.52, 0.72) if unseen else 0.5
    if seed >= 7000:
        swing = rng.uniform(0.48, 0.7)
    for i in range(4 * count):
        bar, pulse = divmod(i, 4)
        change = (bar >= boundary) != direction if not control else direction
        level = amount if change else 0
        freq = 440 * 2 ** ((root + chords[bar % 4] - 69) / 12)
        kick = np.sin(2 * np.pi * (52 * t + 3 * (1 - np.exp(-40 * t)))) * np.exp(-18 * t)
        kick *= 0.5 if pulse == 0 else 0.22
        bass = np.sin(2 * np.pi * freq * t) * np.exp(-2 * t) * 0.18
        high = freq * 2 ** (1 + melody[i % 8] / 12)
        layer = sum(np.sin(2 * np.pi * freq * 2 ** (n / 12) * t) for n in (12, 15, 19)) * 0.045
        hat = rng.normal(0, 0.12, len(t)) * np.exp(-55 * t)
        if unseen:
            # A different rhythm, harmonic series and pickup from the training family.
            high *= 1.5
            layer = np.tanh(2.5 * np.sin(2 * np.pi * high * t)) * 0.085
            bass *= 0.5 + 0.5 * np.cos(4 * np.pi * t / beat)
            if pulse == 2:
                hat += rng.normal(0, 0.11, len(t)) * np.exp(-20 * t)
        if kind == 0:
            bass *= 1 - level
            layer *= 1 - level
        elif kind == 1:
            layer += level * 0.11 * np.sin(2 * np.pi * high * 3 * t)
        elif kind == 2:
            kick *= 1 - level
            bass *= 1 - level
        elif kind == 3:
            layer = (1 - level) * layer + level * 0.12 * np.sin(2 * np.pi * high * 2 * t)
        else:
            hat *= 1 + level
            layer += level * 0.16 * np.sin(2 * np.pi * high * 5 * t) * np.exp(-6 * t)
        if bar == fill and pulse == 0:
            hat *= 3.5
        if seed >= 7000:
            # A reserved instrument and percussion pattern for final evaluation.
            layer += 0.035 * np.sin(2 * np.pi * 2.5 * freq * t) * np.exp(-4 * t)
            if pulse in (1, 3):
                kick += rng.normal(0, 0.08, len(t)) * np.exp(-22 * t)
        offset = round(swing * beat * SR)
        hit = kick + np.roll(hat, offset) + (bass + layer) * env
        start = round((lead + i * beat) * SR)
        out[start : start + len(t)] = hit * rng.uniform(0.8, 1.2)
    return out, lead, beat, None if control else boundary


def records(seed, unseen):
    audio, lead, beat, cut = generate(seed, unseen)
    s = section(audio, 0)
    for bar in range(12, 20):
        at = lead + bar * 4 * beat
        index = round(at / BIN_SECONDS)
        x = describe(s.features.frames, index)
        if x is None:
            raise ValueError(f"Missing training evidence in {seed} at {bar}")
        change = min(s.features.boundary_change(index), s.features.boundary_change(index, 12))
        bias = 0.12 * (bar % 8 == 0) - 0.3 * abs(bar / 24 - 0.62)
        error = min((abs(t - at) for t in s.bars), default=100.0)
        yield [seed, bar, int(cut == bar), change, bias, error, *x]


def song(seed):
    return list(records(seed, 2140 <= seed < 2220 or (seed >= 6000 and seed % 2 == 0)))


if __name__ == "__main__":
    DATA.parent.mkdir(exist_ok=True)
    groups = {}
    for name, first, count in (("test", 7000, 60), ("dev", 6000, 40), ("train", 2000, 220)):
        with ThreadPoolExecutor(max_workers=3) as pool:
            groups[name] = np.array(list(pool.map(song, range(first, first + count))))
        print(name, groups[name].shape, flush=True)
    np.savez(DATA, **groups)
