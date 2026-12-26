"""Adaptive boundary policy and joint optimization on synthetic source clocks."""

from dataclasses import replace
from itertools import pairwise, permutations, product
from uuid import uuid4

import pytest
from relay.audio.analysis import Analysis, Section
from relay.planning.adaptive import ranked, targets
from relay.planning.neighbors import choose_transitions, fits, joint_order, safe_retries
from relay.planning.playlist import PlanRequest, Source, build_plan
from relay.planning.settings import CueSettings


def regular(seconds=48):
    beats = [i / 2 for i in range(seconds * 2)]
    s = Section(120, beats, beats[::4], 1, 1, 1, supported=[True] * len(beats))
    return Analysis(s, s, 0, seconds)


def options(a=None, b=None, **kwargs):
    left, right = a or regular(), b or regular()
    return ranked(
        left,
        right,
        left.end,
        right.end,
        CueSettings(adaptive=True, **kwargs),
        outgoing_id="first",
        incoming_id="second",
    )


def test_alternatives_include_all_safe_lengths_and_honor_choice():
    choices = options()
    assert {p.bars for p in choices} == {None, 2, 4, 8, 16}
    assert {p.technique for p in choices} >= {"beat", "native", "cut"}
    assert not any(p.technique == "ambient" for p in choices)
    assert options(technique="ambient")[0].technique == "ambient"
    assert len({p.candidate_id for p in choices}) == len(choices)
    for p in choices:
        assert p.outgoing_id == "first" and p.incoming_id == "second"
        assert p.skipped_in == p.skipped_out == 0
        assert p.end - p.exit == pytest.approx(p.overlap * p.rate_a)
        assert p.incoming_end - p.entry == pytest.approx(p.overlap * p.rate_b)
        if p.bars:
            assert p.overlap == p.bars * 2
            assert options(candidate=p.candidate_id)[0] == p
            assert options(bars=p.bars)[0] == p
    with pytest.raises(ValueError, match="no longer eligible"):
        options(candidate=choices[0].candidate_id, entry=3.2)


def test_manual_boundaries_and_unavailable_duration():
    assert not any(t.tempo for t in options(b=replace(regular(), start=0.55)))
    edited = options(end=40, entry=4, bars=8)[0]
    assert edited.exit == 24 and edited.skipped_in == 4 and edited.skipped_out == 8
    offgrid = options(entry=2.08)[0]
    assert not offgrid.tempo and offgrid.entry == 2.08 and offgrid.fallback_reason
    small = regular(12)
    assert {t.bars for t in options(small, small)} == {None, 2}
    assert options(small, small, bars=16)[0].fallback_reason
    assert options(technique="native", fade=3.5)[0].overlap == 3.5
    assert options(technique="cut")[0].overlap == 0
    assert options(technique="phrase")[0].tempo is None


def test_targets_confidence_and_backend_independent_of_score(monkeypatch):
    s = regular().intro
    monkeypatch.setattr("relay.audio.stretch.available", lambda: True)
    other = replace(s, bpm=124)
    tempos, reason = targets(s, other, 0.03)
    assert len(tempos) == 3 and not reason
    assert all(max(abs(t / 120 - 1), abs(t / 124 - 1)) <= 0.030001 for t in tempos)
    for weak in (
        replace(s, tempo_confidence=0.8),
        replace(s, phase_confidence=0.2),
        replace(s, bpm=60),
        replace(s, ambiguous=True),
        replace(s, bpm=None),
        replace(s, supported=[]),
        replace(s, bpm=150),
    ):
        assert not targets(s, weak, 0.05)[0]
    monkeypatch.setattr("relay.audio.stretch.available", lambda: False)
    assert not targets(s, other, 0.03)[0]
    assert targets(s, s, 0.03)[0] == (120,)


def test_middle_song_must_survive_even_two_unwarped_blends():
    middle = regular(12)
    fade = options(middle, middle, technique="native", fade=6)[0]
    assert not fits(fade, fade)
    request = PlanRequest(
        analysis_id=uuid4(), adaptive=True, entries=[{"id": i + 50, "source": 0} for i in range(3)]
    )
    plan = build_plan(request, [Source(middle, 12)], 12, lambda _: None)
    assert [e["outgoing_id"] for e in plan["edges"]] == ["50", "51"]
    assert [e["incoming_id"] for e in plan["edges"]] == ["51", "52"]
    assert plan["adjusted"] == 1
    with pytest.raises(ValueError, match="overlap"):
        build_plan(request.model_copy(update={"fade": 6}), [Source(middle, 12)], 12, lambda _: None)


def test_independent_retries_reserve_disjoint_space():
    candidates = options()
    short = next(t for t in candidates if t.bars == 2)
    left = (short, *safe_retries(short, candidates, following=short))
    right = (short, *safe_retries(short, candidates, previous=short))
    assert all(fits(a, b) for a, b in product(left, right))
    assert not any(t.bars == 16 for t in (*left, *right))


@pytest.mark.parametrize("locked", [False, True])
def test_joint_order_against_all_permutations_and_all_compatible_choices(locked):
    ids = (4, 8, 1, 3, 6)
    choices = options()
    long = next(t for t in choices if t.bars == 16)
    short = next(t for t in choices if t.bars == 2)

    def rated(t, n):
        return replace(t, score=replace(t.score, heuristic_out_of_100=n))

    def edges(i, j):
        return (rated(long, 50 + (i + 3 * j) % 31), rated(short, 10 + (5 * i + j) % 23))

    def exhaustive(order):
        rows = [edges(i, j) for i, j in pairwise(order)]
        return max(
            sum(p.score.heuristic_out_of_100 for p in path)
            for path in product(*rows)
            if all(fits(x, y) for x, y in pairwise(path))
        )

    winner = joint_order(ids, edges, locked, lambda _: None)
    assert not locked or winner[0] == ids[0]
    chosen, total, _ = choose_transitions(winner, edges)
    assert len(chosen) == len(ids) - 1
    assert total == max(
        exhaustive(path) for path in permutations(ids) if not locked or path[0] == ids[0]
    )
