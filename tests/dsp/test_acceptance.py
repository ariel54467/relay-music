"""M1 acceptance checks independent of the analyzer's estimated grid."""

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from relay.audio import RATE
from relay.audio.analysis import Analysis, Section
from relay.audio.mix import render
from relay.audio.stretch import CONTEXT, available, stretch


def test_window_retry_preserves_the_length_guard(monkeypatch):
    windows = []

    def truncated(y, rate, incoming, window):
        windows.append(window)

    monkeypatch.setattr("relay.audio.stretch._attempt", truncated)
    with pytest.raises(ValueError, match="length"):
        stretch(np.zeros((10, 2)), 1.01, True)
    assert windows == ["long", "standard"]


@pytest.mark.skipif(not available(), reason="Requires FFmpeg with Rubber Band")
@pytest.mark.parametrize("incoming", [False, True])
@pytest.mark.parametrize("speed", [0.95, 0.975, 1.025, 1.05])
def test_transient_latency_and_stereo(speed, incoming):
    """One-sided pulses check channel identity, duplicated pulses check skew."""
    frames = round((8 + CONTEXT) * RATE)
    audio = np.zeros((frames, 2), dtype=np.float32)
    local = np.array([0.12, 0.5, 1, 2, 3, 4, 5, 6, 7, 7.88])
    source = local if incoming else local + CONTEXT
    for i, t in enumerate(source):
        k = round(t * RATE)
        burst = np.random.default_rng(i).normal(0, 0.13, 320) * np.exp(-np.arange(320) / 85)
        audio[k : k + len(burst)] = burst[:, None] * (
            [1, 0] if i == 1 else [0, 1] if i == 8 else [1, 1]
        )

    result = stretch(audio, speed, incoming)
    # Eight seconds at target speed plus the native context and a 2 s linear ramp.
    expected_frames = round((8 / speed + CONTEXT + (1 - speed)) * RATE)
    assert len(result) == expected_frames
    assert np.isfinite(result).all()
    reference = local / speed + (0 if incoming else CONTEXT + 1 - speed)
    errors = []
    skews = []
    for i, center in enumerate(reference):
        left, right = round((center - 0.09) * RATE), round((center + 0.09) * RATE)
        peak = abs(result[left:right])
        found = np.flatnonzero(peak.max(axis=1) > 0.15 * peak.max())
        assert len(found) and peak.max() > 0.01
        errors.append(1000 * ((left + found[0]) / RATE - center))
        if i in (1, 8):
            channel = int(i == 8)
            assert peak[:, channel].max() > 10 * peak[:, 1 - channel].max()
        else:
            first = np.argmax(peak > 0.15 * peak.max(axis=0), axis=0)
            skews.append(abs(int(first[0]) - int(first[1])))
    print(
        f"{speed:.3f} {'in' if incoming else 'out'}: latency median {np.median(errors):.2f} ms, "
        f"max abs {max(abs(np.array(errors))):.2f} ms, channel skew {max(skews)} frames"
    )
    assert max(skews) <= 2
    assert max(abs(np.array(errors))) < 30


def signals():
    rng = np.random.default_rng(928)
    audio = rng.normal(0, 0.08, (18 * RATE, 2)).astype("float32")
    audio[-1] = [0.7, -0.7]
    second = rng.normal(0, 0.05, audio.shape).astype("float32")
    second[0] = [-0.7, 0.7]
    return audio, second


def test_layered_handoff_on_delivered_wav(tmp_path):
    # Put each song in its own channel to measure their contributions after mastering.
    t = np.arange(18 * RATE) / RATE
    notes = 0.1 * sum(np.sin(2 * np.pi * hz * t) for hz in (50, 500, 6000))
    a = np.column_stack((notes, np.zeros_like(t))).astype("float32")
    b = a[:, ::-1].copy()
    a[-RATE:] = 0
    b[:RATE] = 0
    empty = Section(None, [], [])
    result = render(a, b, Analysis(empty, empty, 0, 17), Analysis(empty, empty, 1, 18), tmp_path)
    assert result["plan"]["gain_envelope"] == "three-band"
    assert result["smart"]["bass_handoff"] == 3
    assert result["smart"]["overlap"] == 6
    assert (result["plan"]["exit"], result["plan"]["entry"]) == (11, 1)
    y, rate = sf.read(tmp_path / "smart.wav")

    def levels(second):
        start = round(second * rate)
        return abs(np.fft.rfft(y[start : start + rate // 5], axis=0))[[10, 100, 1200]]

    at = result["smart"]["start"]
    reference = np.column_stack((levels(at - 1)[:, 0], levels(at + 7)[:, 1]))
    for offset, bass in ((2, [1, 0]), (3.8, [0, 1])):
        low, middle, high = levels(at + offset) / reference
        np.testing.assert_allclose(middle, bass, atol=0.04)
        np.testing.assert_allclose(high, [2**-0.5] * 2, atol=0.002)
        np.testing.assert_allclose(low, bass, atol=0.01)


def test_natural_cut_and_native_fade(tmp_path):
    a, b = signals()
    empty = Section(None, [], [])
    analysis = Analysis(empty, empty, 0, 18)
    result = render(a, b, analysis, analysis, tmp_path)
    cut, sr = sf.read(tmp_path / "original.wav")
    mix, _ = sf.read(tmp_path / "smart.wav")
    fixed, _ = sf.read(tmp_path / "fixed.wav")
    assert sr == RATE and result["plan"]["tempo"] is None
    seam = 14 * sr
    assert len(cut) == 2 * seam
    assert result["original"]["start"] == 14
    assert abs(cut[seam] - cut[seam - 1]).max() < 1e-4
    assert abs(cut[[0, -1]]).max() < 1e-4 and abs(mix[[0, -1]]).max() < 1e-4
    assert len(mix) == 22 * sr
    assert len(fixed) == 24 * sr
    # Exact sample correlation through the original join guards against shifted
    # source timestamps, swapped channels, or a duplicated incoming sample.
    for ch in (0, 1):
        for output, margin in ((cut, 100), (mix, 6 * sr), (fixed, 4 * sr)):
            for actual, original in [
                (output[500 : seam - margin, ch], a[-seam + 500 : -margin, ch]),
                (output[-seam + margin : -500, ch], b[margin : seam - 500, ch]),
            ]:
                assert np.corrcoef(actual, original)[0, 1] > 0.9999
    meter = pyln.Meter(RATE)
    delta = abs(meter.integrated_loudness(cut) - meter.integrated_loudness(mix))
    assert delta < 0.3
    assert max(abs(mix).max(), abs(cut).max()) < 0.9
    print(f"Native fallback: {len(mix) / sr:.3f}s, loudness delta {delta:.4f} LU")
