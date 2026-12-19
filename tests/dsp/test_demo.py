"""Reference musical events live here, outside the analysis and render code."""

from concurrent.futures import CancelledError
from dataclasses import replace
from time import perf_counter

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from relay.audio import RATE
from relay.audio.analysis import analyze
from relay.audio.decode import decode
from relay.audio.fixtures import create
from relay.audio.mix import plan, render
from relay.audio.stretch import CONTEXT, available, stretch
from scipy.signal import find_peaks


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    tracks = []
    analyses = []
    for index in range(2):
        path = tmp_path_factory.mktemp("pair") / "song.wav"
        create(path, bool(index))
        signal, warnings = decode(path)
        assert not warnings and len(signal) >= 40 * RATE
        tracks.append(signal)
        analyses.append(analyze(signal))
    return (*tracks, *analyses)


def test_source_tempo_and_downbeats(pair):
    for analysis, tempo, origin in zip(pair[2:], (120, 122), (0, 0.32), strict=True):
        for window in (analysis.intro, analysis.outro):
            assert abs(window.bpm - tempo) < 1
            offsets = (np.array(window.bars) - origin) / (60 / tempo)
            distance = abs(offsets - 4 * np.round(offsets / 4)) * 60 / tempo
            print(f"{tempo} BPM measured {window.bpm:.3f}, bar max {1000 * max(distance):.2f} ms")
            assert max(distance) < 0.03
            assert window.phase_confidence > 0.8 and window.tempo_confidence > 0.8


def test_pair_section_evidence(pair):
    a, b, aa, bb = pair
    for window in (aa.intro, aa.outro, bb.intro, bb.outro):
        features = window.features
        assert features.loudness_lufs is not None and features.onset_density > 0
        print("Section key", features.key)
    assert aa.outro.features.key.name == "A minor"
    assert bb.intro.features.key.name == "E minor"
    score = plan(aa, bb, len(a) / RATE, len(b) / RATE).score
    print("Demo score", score)
    assert 0 < score.heuristic_out_of_100 <= 100
    assert score.components["harmony"] == 0.8
    assert score.components["energy"] and score.components["timbre"]


@pytest.mark.skipif(not available(), reason="Requires FFmpeg with Rubber Band")
def test_percussion_in_rendered_wav(pair, tmp_path):
    before = perf_counter()
    data = render(*pair, tmp_path)
    print(f"Offline render {perf_counter() - before:.2f}s")
    assert data["plan"]["method"] == "Beat matched"
    levels = []
    for mode in ("original", "fixed", "smart"):
        audio, rate = sf.read(tmp_path / f"{mode}.wav")
        preview = data[mode]
        assert preview["start"] >= 6
        assert len(audio) / rate - preview["start"] - preview["overlap"] >= 6
        assert rate == RATE and audio.shape[1] == 2
        assert np.isfinite(audio).all() and np.max(abs(audio)) < 0.9
        levels.append(pyln.Meter(rate).integrated_loudness(audio))
        edges = [round(rate * t) for t in (preview["start"], preview["start"] + preview["overlap"])]
        jump = max(np.abs(audio[i] - audio[i - 1]).max() for i in edges)
        print(
            f"{mode}: {len(audio) / rate:.3f}s, peak {np.max(abs(audio)):.4f}, level {levels[-1]:.3f} LUFS, seam delta {jump:.4f}"
        )
        assert jump < 0.3
    assert max(levels) - min(levels) < 0.3
    assert data["fixed"]["overlap"] == 4 and data["fixed"]["start"] == 10
    assert abs(preview["overlap"] - 16 * 60 / 121) < 0.01
    # Detect physical high-frequency drum attacks in the final PCM, without
    # using the beat markers or asking the tracker to predict events.
    change = abs(np.diff(audio.mean(axis=1)))
    hop = 44
    envelope = np.maximum.reduceat(change, np.arange(0, len(change), hop))
    hits, _ = find_peaks(envelope, distance=335, height=0.035)
    measured = hits * hop / rate
    expected = preview["start"] + np.arange(16) * 60 / 121
    chosen = np.argmin(abs(measured[None, :] - expected[:, None]), axis=1)
    errors = abs(measured[chosen] - expected) * 1000
    missed = np.count_nonzero(errors > 60)
    print(f"16 hits, median {np.median(errors):.2f} ms, max {max(errors):.2f} ms, missed {missed}")
    assert len(set(chosen)) == 16 and missed == 0 and np.median(errors) < 30
    assert (envelope[hits[chosen]].reshape(4, 4).argmax(axis=1) == 0).all()


def test_native_blend_does_not_change_fixed_timing(pair, tmp_path):
    results = []
    for i, seconds in enumerate((0.5, 3.4, 6.0)):
        result = render(*pair, tmp_path, fade=seconds, end=46 - i, entry=i)
        p = result["plan"]
        assert p["method"] == "Custom fade" and p["tempo"] is None
        assert p["rate_a"] == p["rate_b"] == 1
        assert p["exit"] == 46 - i - seconds
        assert p["score"]["components"]["phrase"] is None
        assert result["smart"]["overlap"] == pytest.approx(seconds)
        assert result["original"]["overlap"] == 0
        assert result["fixed"]["duration"] == 24
        assert result["fixed"]["overlap"] == 4
        results.append(sf.read(tmp_path / "fixed.wav")[0][:, 0])
    for signal in results[1:]:
        assert np.corrcoef(signal, results[0])[0, 1] > 0.99999
    for seconds in (float("nan"), 0, 6.1):
        with pytest.raises(ValueError, match="native fade"):
            plan(pair[2], pair[3], 48, 48, fade=seconds)


def test_unwarped_fallback(pair, tmp_path, monkeypatch):
    a, b, aa, bb = pair
    assert (
        plan(aa, replace(bb, intro=replace(bb.intro, bpm=85)), len(a) / RATE, len(b) / RATE).tempo
        is None
    )
    monkeypatch.setattr("relay.audio.mix.available", lambda: False)
    data = render(*pair, tmp_path)
    assert data["plan"]["method"] == "Short fade"
    assert data["plan"]["score"]["components"]["phrase"] is None
    assert "unavailable" in data["plan"]["reason"]
    signal, rate = sf.read(tmp_path / "smart.wav")
    assert abs(len(signal) / rate - 26.8) < 0.001
    assert np.isfinite(signal).all() and abs(signal).max() < 1


def test_preview_budget_and_cancellation_between_writes(pair, tmp_path, monkeypatch):
    monkeypatch.setattr("relay.audio.mix.available", lambda: False)
    with pytest.raises(ValueError, match="workspace"):
        render(*pair, tmp_path, max_bytes=100)
    assert not list(tmp_path.iterdir())

    def checkpoint():
        if (tmp_path / "original.wav").exists():
            raise CancelledError

    with pytest.raises(CancelledError):
        render(*pair, tmp_path, checkpoint=checkpoint)
    assert (tmp_path / "original.wav").is_file()
    assert not (tmp_path / "smart.wav").exists()


@pytest.mark.skipif(not available(), reason="Requires FFmpeg with Rubber Band")
@pytest.mark.parametrize(
    "speed,incoming", [(1.025, False), (0.975, True), (1.00825, False), (0.9919, True)]
)
def test_stretch_keeps_pitch_and_channels(speed, incoming):
    t = np.arange(round(RATE * (8 + CONTEXT))) / RATE
    sine = 0.22 * np.sin(2 * np.pi * 440 * t)
    x = np.column_stack([sine, sine])
    y = stretch(x, speed, incoming)
    assert (len(y) < len(x)) == bool(speed > 1)
    assert np.max(abs(y[:, 0] - y[:, 1])) < 1e-4
    cut = y[RATE : 5 * RATE, 0] if incoming else y[-5 * RATE : -RATE, 0]
    peak_hz = np.argmax(abs(np.fft.rfft(cut))) * RATE / len(cut)
    assert abs(peak_hz - 440) < 1
