"""Original 24-bar electronic sketches, synthesized offline."""

from dataclasses import dataclass

import numpy as np
import soundfile as sf

from . import RATE


@dataclass(frozen=True)
class Sketch:
    name: str
    bpm: int
    root: int
    seed: int


CATALOG = (
    Sketch("Afterglow", 120, 45, 209),
    Sketch("Nightfall", 122, 40, 72),
    Sketch("Overpass", 142, 42, 501),
    Sketch("Low Tide", 98, 38, 407),
    Sketch("Streetlights", 139, 47, 731),
)
DEMO_ORDER = (0, 2, 3, 4, 1)


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def create(path, index: int):
    sketch = CATALOG[index]
    second = index % 2 == 1
    rng = np.random.default_rng(sketch.seed)
    beat = 60 / sketch.bpm
    delay = 0.32 if second else 0.0
    root = sketch.root
    chords = [(0, 3, 7, 10), (-4, 0, 3, 7), (-7, -4, 0, 3), (-2, 2, 5, 9)]
    motif = [7, 10, 14, 12, 7, 3, 5, 7] if second else [12, 7, 3, 5, 10, 7, 5, 3]
    if index >= 2:
        motif = motif[index:] + motif[:index]
    mix = np.zeros((round((delay + 96 * beat) * RATE), 2), dtype=np.float32)

    def add(at, signal, pan=0.0):
        start = round((delay + at * beat) * RATE)
        segment = mix[start : start + len(signal)]
        segment += signal[: len(segment), None] * np.sqrt([1 - pan, 1 + pan])

    def seconds(length):
        return np.arange(round(length * RATE)) / RATE

    def note(at, midi, length, volume, pan, attack, decay):
        t = seconds(length)
        phase = 2 * np.pi * hz(midi) * t
        wave = np.sin(phase) + 0.19 * np.sin(2.002 * phase) + 0.07 * np.sin(3 * phase)
        env = np.minimum(t / attack, 1) * np.minimum((length - t) / 0.042, 1)
        add(at, volume * wave * env * np.exp(-t * decay), pan)

    for i in range(96):
        bar, pulse = divmod(i, 4)
        sparse = bar < 4 if second else bar >= 20
        t = seconds(0.36)
        kick = np.sin(2 * np.pi * (50 * t + 4.6 * (1 - np.exp(-35 * t)))) * np.exp(-13 * t)
        kick += 0.25 * rng.normal(size=len(t)) * np.exp(-420 * t)
        add(i, (0.55 if not pulse else 0.32) * kick)
        t = seconds(0.12)
        if not pulse:
            add(i, 0.16 * np.exp(-33 * t) * np.diff(rng.normal(size=len(t) + 1)), -0.16)
        elif pulse & 1:
            add(i, 0.09 * np.exp(-28 * t) * rng.normal(size=len(t)), 0.1)
        add(i + 0.5, 0.039 * np.exp(-57 * t) * np.diff(rng.normal(size=len(t) + 1)), 0.42)
        chord = chords[bar % 4]
        note(i + 0.03, root - 12 + (0 if sparse else chord[0]), beat * 0.84, 0.13, 0, 0.02, 3)
        if sparse:
            continue
        if not pulse:
            for j, offset in enumerate(chord):
                note(i, root + 12 + offset, beat * 3.98, 0.049, (-1) ** j * 0.54, 0.09, 0.73)
        idx = (i + bar // 4) % 8
        start = i + (0.5 if (pulse + int(second)) % 2 else 0)
        for echo in range(3):
            note(
                start + echo * 0.75,
                root + 24 + motif[idx],
                beat * 1.5,
                0.085 * 0.36**echo,
                (-1) ** echo * 0.31,
                0.009,
                5.4,
            )
    mix[-2205:] *= np.linspace(1, 0, 2205)[:, None]
    mix *= 0.88 / np.max(np.abs(mix))
    sf.write(path, mix, RATE, subtype="PCM_24")
