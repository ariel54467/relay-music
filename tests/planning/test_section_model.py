"""Exercise the shipped model and its fail-safe behavior without external audio."""

import json
from dataclasses import replace

import numpy as np
import pytest
from relay.audio import boundary_model as model
from relay.audio.features import Frame


def test_repeated_kicks_can_recover_swung_clock():
    from relay.audio.analysis import ANALYSIS_RATE, _bass_clock

    beat = 0.5
    t = np.arange(ANALYSIS_RATE // 2) / ANALYSIS_RATE
    kick = np.sin(2 * np.pi * 65 * t) * np.exp(-18 * t)
    times = np.arange(32) * beat + beat * 0.67
    flat = np.tile(kick, 32)
    assert _bass_clock(flat, times, beat, times[0]) is None
    accented = flat.copy().reshape(32, -1)
    accented[::4] *= 2
    recovered = _bass_clock(accented.ravel(), times, beat, times[0])
    assert len(recovered) >= 28
    assert max(abs(recovered - np.round(recovered / beat) * beat)) < 0.025
    assert _bass_clock(accented.ravel(), times, beat, 0) is None


def test_artifact_and_acoustic_evidence():
    classifier = model.load()
    assert classifier is not None
    a = Frame(0.05, None, 1, (0.9, 0.1, 0, 0), (1,) + (0,) * 11, 150, (0,) * 12, 1)
    b = replace(a, rms=0.2, bands=(0, 0, 0.6, 0.4), mfcc=(15,) * 12, centroid_hz=2500)
    frames = (a,) * 12 + (b,) * 12
    assert model.predict(frames, 12) > model.predict((a,) * 24, 12)
    assert model.predict(frames, 11) is None
    assert model.predict((replace(a, confidence=0),) * 24, 12) is None
    assert model.predict((replace(a, rms=np.nan),) * 24, 12) is None
    assert model.combine(0.2, 0.8) == pytest.approx(0.47)


def test_bad_artifact_and_missing_model_fall_back(tmp_path, monkeypatch):
    path = tmp_path / "sections.json"
    assert model.load(path) is None
    path.write_text("{", encoding="utf-8")
    assert model.load(path) is None
    valid = json.loads(model.PATH.read_text(encoding="utf-8"))
    for key, value in (
        ("kind", "unknown"),
        ("version", "future"),
        ("intercept", "nan"),
    ):
        path.write_text(json.dumps({**valid, key: value}), encoding="utf-8")
        assert model.load(path) is None
    for tree in ([], [18, 1, 0, 0], [1, float("inf"), 1, 0], [0, 0, 1, [1, 0, 1, [1, 0, 1, 1]]]):
        path.write_text(json.dumps({**valid, "kind": "boosted", "trees": [tree] * 60}))
        assert model.load(path) is None
    for key, value in (("scale", [0] * 18), ("weights", [])):
        path.write_text(json.dumps({**valid, "kind": "logistic", key: value}))
        assert model.load(path) is None
    monkeypatch.setattr(model, "MODEL", None)
    assert model.combine(0.3, model.predict((), 0)) == 0.3
