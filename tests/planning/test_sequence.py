from itertools import pairwise, permutations
from math import fsum
from random import Random

import pytest
from relay.planning.sequence import sequence


def total(order, scores):
    return fsum(scores[a][b] for a, b in pairwise(order))


def exhaustive(scores, locked):
    # Open paths, not cycles. Enumerate input positions, even for repeated sources.
    positions = range(len(scores))
    choices = permutations(positions)
    if locked:
        choices = (p for p in choices if p[0] == 0)
    return max(choices, key=lambda p: total(p, scores))


def matrix(n, seed):
    rng = Random(seed)
    return [[rng.randrange(101) if a != b else 0 for b in range(n)] for a in range(n)]


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("n", range(2, 9))
def test_exact_matches_exhaustive_directed_paths(n, locked):
    ids = tuple(200 - 2 * i for i in range(n))
    for seed in range(3):
        scores = matrix(n, seed)
        expected = exhaustive(scores, locked)
        result = sequence(ids, scores, lock_first=locked)
        assert result.method == "exact"
        assert result.order == tuple(ids[i] for i in expected)
        assert result.total == total(expected, scores)
        assert result.baseline == total(range(n), scores)
        assert result.total >= result.baseline


@pytest.mark.parametrize("cutoff", [2, 12])
def test_tied_scores_preserve_input_including_repeated_sources(cutoff):
    ids = (9, 7, 4, 8)
    scores = [[100] * 4 for _ in ids]
    result = sequence(ids, scores, cutoff=cutoff)
    assert result.order == ids
    assert result.total == result.baseline == 300


def test_not_a_round_trip_and_no_duplicate_collapse():
    # First and third positions are copies of the same song.
    scores = [[0, 2, 8], [7, 0, 7], [8, 2, 0]]
    assert sequence([3, 2, 1], scores).order == (2, 3, 1)
    assert sequence([3, 2, 1], scores, lock_first=True).total == 10
    assert sequence([3, 2, 1], scores, preserve=True).total == 9


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("n", [4, 8, 13, 37, 200])
def test_search_is_repeatable_and_keeps_baseline_and_locks(n, locked):
    ids = list(range(n))
    scores = matrix(n, 45)
    result = sequence(ids, scores, cutoff=3, lock_first=locked)
    assert result.method == "heuristic"
    assert result == sequence(ids, scores, cutoff=3, lock_first=locked)
    assert sorted(result.order) == ids
    assert not locked or result.order[0] == 0
    assert result.total == total(result.order, scores)
    assert result.total >= result.baseline == total(ids, scores)
    if n <= 8:
        assert result.total <= total(exhaustive(scores, locked), scores)


def test_relocation_beats_every_greedy_seed():
    scores = [[0, 0, 1, 1], [5, 0, 2, 4], [4, 9, 0, 3], [9, 0, 9, 0]]
    # With input-position tie breaks the best greedy start scores 19.
    result = sequence(range(4), scores, cutoff=2)
    assert result.order == (3, 2, 1, 0)
    assert result.total == 23


def test_search_keeps_stronger_input_even_if_greedy_starts_lose():
    scores = [[0, 80, 81, 0], [0, 0, 80, 0], [0, 0, 0, 80], [0, 0, 0, 0]]
    result = sequence(range(4), scores, cutoff=2)
    assert result.order == (0, 1, 2, 3)
    assert result.total == result.baseline == 240


def test_preserve_wins_over_search():
    ids = (90, 1, 2)
    scores = [[0, 0, 90], [0, 0, 0], [0, 99, 0]]
    result = sequence(ids, scores, preserve=True)
    assert result.method == "preserved"
    assert result.order == ids
    assert result.total == result.baseline == 0


@pytest.mark.parametrize(
    "ids, scores",
    [
        ([], []),
        ([1], [[0]]),
        ([1, 1], [[0, 0], [0, 0]]),
        (range(201), [[0] * 201] * 201),
        ([1, 2], [[0, 1]]),
        ([1, 2], [[0, 1], [0]]),
        *[([1, 2], [[0, v], [1, 0]]) for v in (float("nan"), float("inf"), -1, 101)],
    ],
)
def test_invalid_inputs(ids, scores):
    with pytest.raises(ValueError):
        sequence(ids, scores)


@pytest.mark.parametrize("cutoff", [-1, 1, 2.5, 100])
def test_bound_exact_work(cutoff):
    with pytest.raises(ValueError):
        sequence([1, 2], [[0, 1], [1, 0]], cutoff=cutoff)
