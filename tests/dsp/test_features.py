"""Independent pitch and dynamics probes without demo metadata."""

from dataclasses import asdict
from json import dumps

import numpy as np
import pytest
from relay.audio.analysis import ANALYSIS_RATE, section
from relay.audio.features import FRAME, estimate_key


def chord(notes, seconds=5):
    t = np.arange(seconds * ANALYSIS_RATE) / ANALYSIS_RATE
    pitches = [440 * 2 ** ((note - 69) / 12) for note in notes]
    return sum(0.1 * np.sin(2 * np.pi * hz * t) for hz in pitches).astype("float32")


@pytest.mark.parametrize(
    "notes,name",
    [
        ((60, 64, 67), "C major"),
        ((57, 60, 64), "A minor"),
        ((54, 58, 61), "F# major"),
        ((52, 55, 59), "E minor"),
    ],
)
def test_tonal_features_without_a_beat(notes, name):
    y = chord(notes)
    s = section(y, 17.5)
    f = s.features
    assert s.bpm is None and s.offset == 17.5
    assert f.key.name == name and 0 < f.key.confidence <= 1
    assert len(f.chroma) == len(f.mfcc) == 12
    assert sum(f.chroma) == pytest.approx(1)
    assert len(f.rms) == 1 + len(y) // FRAME
    assert 100 < f.centroid_hz < 500
    assert f.loudness_lufs < 0 and f.onset_density == 0
    dumps(asdict(s), allow_nan=False)


def test_dynamics_and_onsets():
    y = chord((60, 64, 67), 6)
    t = np.arange(len(y)) / ANALYSIS_RATE
    pulses = (y * np.exp(-12 * (t % 0.5))).astype("float32")
    loud = section(pulses, 0).features
    soft = section(pulses / 2, 0).features
    assert 1.5 <= loud.onset_density <= 2.5
    assert loud.loudness_lufs - soft.loudness_lufs == pytest.approx(6.02, abs=0.1)
    assert np.max(loud.rms) > 3 * np.median(loud.rms)
    assert np.allclose(loud.rms, 2 * np.array(soft.rms))


def test_weak_tonal_evidence():
    silent = section(np.zeros(ANALYSIS_RATE), 0)
    assert silent.features is None and silent.bpm is None
    noise = np.random.default_rng(3).normal(0, 0.08, 5 * ANALYSIS_RATE)
    for y in (noise, chord((69,)), chord((60, 67))):
        assert section(y, 0).features.key is None
    for chroma in (np.zeros(12), np.ones(12), np.tile([1.0, 0.0, 0.0], 4)):
        assert estimate_key(chroma) is None
