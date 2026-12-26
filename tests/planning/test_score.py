from dataclasses import replace
from math import exp, log

import pytest
from relay.audio.analysis import Analysis, Section
from relay.audio.cues import Candidate
from relay.audio.features import Features, Key
from relay.audio.mix import plan
from relay.planning.score import Weights, harmony, score_cue, score_edge

C = Key(0, "major", 0.8)
FEATURES = Features((1 / 12,) * 12, C, (0.1,) * 350, -18, 2, 1000, (0.0,) * 12)
BEATS = [i / 2 for i in range(64)]
BASE = Section(120, BEATS, BEATS[::4], 1, 1, 1, features=FEATURES)
PAIR = Analysis(BASE, BASE, 0, 32)
CUE = Candidate(24, 32, 0, 1, 0, 0, 0, 8)


def with_features(**kwargs):
    return replace(BASE, features=replace(FEATURES, **kwargs))


def test_harmonic_table_and_wraparound():
    for root in range(12):
        major = replace(C, tonic=root)
        minor = Key((root + 9) % 12, "minor", 0.7)
        assert harmony(major, minor) == harmony(minor, major) == 0.9
        for key in (major, minor):
            assert harmony(key, key) == 1
            fifth = replace(key, tonic=(key.tonic + 7) % 12)
            assert harmony(key, fifth) == harmony(fifth, key) == 0.8
            assert harmony(key, replace(key, tonic=(key.tonic + 1) % 12)) == 0.2
            assert harmony(key, None) is None


@pytest.mark.parametrize(
    "component,change",
    [
        ("tempo", lambda d: replace(BASE, bpm=120 + d)),
        ("energy", lambda d: with_features(loudness_lufs=-18 + d)),
        ("energy", lambda d: with_features(onset_density=2 + d)),
        ("energy", lambda d: with_features(rms=(0.1 * (1 + d),) * 350)),
        ("timbre", lambda d: with_features(centroid_hz=1000 + d * 500)),
        ("timbre", lambda d: with_features(mfcc=(10 * d,) * 12)),
        ("phrase", lambda d: replace(BASE, bar_confidence=1 - 0.1 * d)),
    ],
)
def test_wider_gap_reduces_only_its_component_and_total(component, change):
    scores = [score_cue(BASE, change(d), CUE) for d in (0, 2, 5)]
    best, near, far = [s.components[component] for s in scores]
    assert 1 == best > near > far >= 0
    totals = [s.heuristic_out_of_100 for s in scores]
    assert 100 == pytest.approx(totals[0])
    assert totals[0] > totals[1] > totals[2] >= 0
    assert all(v == 1 for k, v in scores[-1].components.items() if k != component)


def test_weights_coverage_and_edits():
    other = replace(with_features(key=None), bpm=124)
    score = score_cue(BASE, other, CUE)
    similarity = exp(-abs(log(120 / 124)) / 0.06)
    assert score.components["tempo"] == pytest.approx(similarity)
    assert score.components["harmony"] is None
    assert score.coverage == pytest.approx(0.75)
    assert score.heuristic_out_of_100 == pytest.approx(100 * (0.3 * similarity + 0.45))
    tempo_only = Weights(1, 0, 0, 0, 0)
    assert score_cue(BASE, other, CUE, tempo_only).heuristic_out_of_100 == pytest.approx(
        100 * similarity
    )
    assert score_cue(BASE, other, CUE, Weights(0, 1, 0, 0, 0)).heuristic_out_of_100 == 0
    shorter = score_cue(BASE, other, replace(CUE, skipped_out=1))
    longer = score_cue(BASE, other, replace(CUE, skipped_in=2))
    assert score.heuristic_out_of_100 > shorter.heuristic_out_of_100 > longer.heuristic_out_of_100
    for value in (-1, 0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            Weights(0, value, 0, 0, 0)


def test_absent_or_unreliable_evidence():
    missing = score_cue(BASE, Section(None, [], []), replace(CUE, support=None))
    assert missing.coverage == missing.heuristic_out_of_100 == 0
    assert all(v is None for v in missing.components.values())
    for unreliable in (
        replace(BASE, bpm=0),
        replace(BASE, bpm=60),
        replace(BASE, bpm=float("nan")),
        replace(BASE, tempo_confidence=0.1),
        replace(BASE, ambiguous=True),
    ):
        score = score_cue(BASE, unreliable, CUE)
        assert score.components["tempo"] is score.components["phrase"] is None
        assert score.coverage == pytest.approx(0.5)
    assert score_cue(BASE, with_features(loudness_lufs=None), CUE).components["energy"] is None
    assert score_cue(BASE, with_features(mfcc=()), CUE).components["timbre"] is None


def test_partial_fade_window_is_not_complete_energy_evidence():
    # Only the final 30 seconds of this 100-second track were analyzed.
    a = replace(PAIR, outro=replace(BASE, offset=70), end=100)
    partial = plan(a, PAIR, 100, 32, end=70.5, entry=0.25)
    complete = plan(a, PAIR, 100, 32, end=72.5, entry=0.25)
    assert partial.score.components["energy"] is None
    assert complete.score.components["energy"] == pytest.approx(1)
    assert complete.score.coverage - partial.score.coverage == pytest.approx(0.15)


def test_phrase_support_and_sustained_conflict():
    full = score_cue(BASE, BASE, CUE)
    sparse = score_cue(BASE, BASE, replace(CUE, support=0.875))
    clash = score_cue(BASE, BASE, replace(CUE, support=0.875, sustain=0.01))
    assert full.heuristic_out_of_100 > sparse.heuristic_out_of_100 > clash.heuristic_out_of_100
    assert clash.components["phrase"] == pytest.approx(0.875 / 2)


def test_direction_and_competing_cues(monkeypatch):
    # Both final bars preserve music. The earlier one avoids two seconds of silence.
    outro = with_features(rms=(0.1,) * 323 + (0.0,) * 27)
    a = replace(PAIR, intro=with_features(key=None), outro=outro, end=30)
    cue, score = score_edge(a, PAIR, 32, 32)
    assert cue.end == 30 and cue.entry == 0
    assert score.heuristic_out_of_100 == pytest.approx(100)
    assert score_edge(PAIR, a, 32, 32)[1].heuristic_out_of_100 == pytest.approx(75)
    assert score_edge(a, PAIR, 32, 32, end=32)[1].heuristic_out_of_100 < 100
    assert score_edge(a, PAIR, 32, 32, weights=Weights(1, 0, 0, 0, 0))[0].end == 32
    assert score_edge(replace(a, end=32), PAIR, 32, 32)[0].end == 32
    monkeypatch.setattr("relay.audio.mix.available", lambda: True)
    assert plan(a, PAIR, 32, 32).end == 30
    assert plan(a, PAIR, 32, 32, end=32).end == 32
    rounded = plan(PAIR, PAIR, 32, 32, end=29.995, entry=2.001)
    assert rounded.tempo == 120 and rounded.score.edit_factor == pytest.approx(exp(-4.006 / 20))


def test_scoring_cannot_override_safety(monkeypatch):
    monkeypatch.setattr("relay.audio.mix.available", lambda: True)
    harmony_only = Weights(0, 1, 0, 0, 0)
    for intro in (replace(BASE, bpm=145), replace(BASE, bar_confidence=0.1)):
        result = plan(PAIR, replace(PAIR, intro=intro), 32, 32, weights=harmony_only)
        assert result.score.heuristic_out_of_100 == 100
        assert result.method == "6 s EQ blend" and result.score.components["phrase"] is None
        assert result.tempo is None and result.rate_a == result.rate_b == 1
    edited = plan(PAIR, PAIR, 32, 32, end=29.3, entry=1.7)
    assert edited.method == "Short fade"
    assert edited.score.edit_factor == pytest.approx(exp(-4.4 / 20))
