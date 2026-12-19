"""Boundary, confidence and override checks using original click patterns."""

from dataclasses import replace

import numpy as np
import pytest
from relay.audio import RATE
from relay.audio.analysis import ANALYSIS_RATE, Analysis, Section, section
from relay.audio.cues import candidates
from relay.audio.mix import plan, render


def clicks(*, pickup=False, missing=(), tempo_change=False):
    sr = ANALYSIS_RATE
    y = np.zeros(sr * 28, dtype="float32")
    t = np.arange(round(0.09 * sr)) / sr
    tick = np.sin(2 * np.pi * 1200 * t) * np.exp(-32 * t)
    for i in range(52):
        if i in missing:
            continue
        at = round((0.25 + i * 0.5 + (max(0, i - 24) * 0.045 if tempo_change else 0)) * sr)
        y[at : at + len(tick)] += (0.9 if i % 4 == int(pickup) else 0.32) * tick
    return y


def test_pickup_does_not_become_downbeat():
    s = section(clicks(pickup=True), 5)
    assert s.bpm == pytest.approx(120, abs=1)
    assert s.bars[0] == pytest.approx(5.75, abs=0.04)
    assert s.bar_confidence > 0.3


def test_missing_beats_and_tempo_change():
    steady = section(clicks(), 0)
    holes = section(clicks(missing=(8, 12, 16, 21, 29, 33, 39, 43)), 0)
    changing = section(clicks(tempo_change=True), 0)
    assert holes.missing >= 6
    assert holes.tempo_confidence < steady.tempo_confidence
    assert changing.phase_confidence < 0.68 or changing.tempo_confidence < 0.85


def grid(bpm=120, start=0, end=32):
    beats = np.arange(start, end, 60 / bpm).tolist()
    s = Section(bpm, beats, beats[::4], 1, 1, 0.9)
    return Analysis(s, s, start, end)


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr("relay.audio.mix.available", lambda: True)
    return grid()


@pytest.mark.parametrize("bpm", [60, 240])
def test_half_double_time_ambiguity(ready, bpm):
    p = plan(ready, grid(bpm), 32, 32)
    assert p.tempo is None
    assert "half" in p.reason.lower() and "double" in p.reason.lower()


def test_tolerance_and_hard_limit(ready):
    assert plan(ready, grid(124), 32, 32, tolerance=0.01).tempo is None
    assert plan(ready, grid(124), 32, 32, tolerance=0.03).tempo == 122
    assert plan(ready, grid(140), 32, 32, tolerance=0.05).tempo is None
    for invalid in (float("nan"), -0.1, 0.051):
        with pytest.raises(ValueError):
            plan(ready, ready, 32, 32, tolerance=invalid)


def test_no_automatic_pickup_or_tail_removal(ready):
    pickup = replace(grid(start=0.5), start=0.01)
    assert plan(ready, pickup, 32, 32).tempo is None
    assert plan(ready, ready, 32.6, 32).end == 32
    assert plan(replace(ready, end=32.6), ready, 32.6, 32).tempo is None
    assert plan(ready, replace(ready, start=1), 32, 32).tempo is None


def test_search_returns_alternatives_and_explicit_skip(ready):
    options = candidates(ready, ready, 32, 32)
    assert len(options) > 2
    assert options[0].end == 32 and options[0].entry == 0
    assert any(c.end == 30 and c.entry == 2 for c in options)
    edited = plan(ready, ready, 32, 32, end=30, entry=2)
    assert edited.exit == 22 and edited.tempo == 120
    assert edited.skipped_out == 2 and edited.skipped_in == 2
    off_grid = plan(ready, ready, 32, 32, end=30.3, entry=2.5)
    assert off_grid.tempo is None and off_grid.exit == pytest.approx(29.1)
    assert off_grid.entry == 2.5
    assert plan(ready, ready, 32, 32, end=30.05, entry=1.95).tempo is None
    for end, entry in [(33, 0), (1, 0), (30, -1), (30, 30), (30, float("nan"))]:
        with pytest.raises(ValueError):
            plan(ready, ready, 32, 32, end=end, entry=entry)


def test_low_local_support_vetoes_only_affected_region(ready):
    supported = [True] * len(ready.outro.beats)
    supported[-10:-5] = [False] * 5
    damaged = replace(ready, outro=replace(ready.outro, supported=supported))
    assert plan(damaged, ready, 32, 32).tempo is None
    assert plan(damaged, ready, 32, 32, end=26).tempo == 120


def test_manual_native_fade_renders_selected_boundaries(tmp_path, ready):
    import soundfile as sf

    t = np.arange(32 * RATE) / RATE
    y = np.sin(2 * np.pi * 330 * t).astype("float32") * 0.15
    a = np.column_stack([y, y])
    b = a.copy()
    a[30 * RATE :] *= -1
    b[: 2 * RATE] *= -1
    result = render(a, b, ready, ready, tmp_path, end=29.5, entry=2.5)
    assert result["plan"]["method"] == "Short fade"
    assert result["original"]["duration"] == pytest.approx(33)
    assert result["smart"]["duration"] == pytest.approx(26.8)
    original, sr = sf.read(tmp_path / "original.wav")
    smart, _ = sf.read(tmp_path / "smart.wav")
    assert np.corrcoef(smart[sr : 2 * sr, 0], original[sr : 2 * sr, 0])[0, 1] > 0.99
    assert np.corrcoef(smart[-2 * sr : -sr, 0], original[-2 * sr : -sr, 0])[0, 1] > 0.99
    assert np.corrcoef(original[15 * sr : 16 * sr, 0], y[:sr])[0, 1] < -0.99


def test_fixed_reference_reaches_music_beyond_silent_boundaries(tmp_path, ready):
    rng = np.random.default_rng(4)
    a = rng.normal(0, 0.1, (32 * RATE, 2)).astype("float32")
    b = a.copy()
    a[16 * RATE :] = 0
    b[: 16 * RATE] = 0
    result = render(
        a,
        b,
        replace(ready, end=16),
        replace(ready, start=16),
        tmp_path,
        end=16,
        entry=16,
        fade=2,
    )
    assert result["fixed"]["duration"] == 36
    assert result["fixed"]["overlap"] == 4
    assert result["smart"]["duration"] == 26
