"""Choose an open path through a directed matrix of transition scores."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from math import fsum, isfinite
from typing import Literal

DEFAULT_CUTOFF = 12
MAX_CUTOFF = 15
MAX_ENTRIES = 200
MAX_MOVES = 24
Matrix = Sequence[Sequence[float]]


@dataclass(frozen=True)
class Order:
    order: tuple[int, ...]
    baseline: float
    total: float
    method: Literal["preserved", "exact", "heuristic"]


def _total(path, scores):
    return fsum(scores[i][j] for i, j in pairwise(path))


def _exact(scores: Matrix, locked: bool):
    """Store the best suffix value and its first step for each (last, remaining)."""
    full = (1 << len(scores)) - 1

    @cache
    def best(last, remaining):
        if not remaining:
            return 0.0, None
        value, step = -1.0, None
        bits = remaining
        while bits:
            bit = bits & -bits
            bits ^= bit
            i = bit.bit_length() - 1
            suffix, _ = best(i, remaining ^ bit)
            candidate = scores[last][i] + suffix
            if candidate > value:
                value, step = candidate, i
        return value, step

    first = 0 if locked else max(range(len(scores)), key=lambda i: best(i, full ^ (1 << i))[0])
    path = [first]
    remaining = full ^ (1 << first)
    while remaining:
        _, step = best(path[-1], remaining)
        path.append(step)
        remaining ^= 1 << step
    best.cache_clear()
    return path


def _improve(path, scores: Matrix, locked: bool):
    """Relocate one occurrence per pass. Only the broken and added edges change."""
    start = int(locked)
    n = len(path)
    for _ in range(MAX_MOVES):
        best_gain, move = 1e-10, None
        for i in range(start, n):
            item = path[i]
            rest = path[:i] + path[i + 1 :]
            loss = scores[path[i - 1]][item] if i else 0
            if i + 1 < n:
                loss += scores[item][path[i + 1]]
                if i:
                    loss -= scores[path[i - 1]][path[i + 1]]
            for j in range(start, n):
                if i == j:
                    continue
                gain = scores[rest[j - 1]][item] if j else 0
                if j + 1 < n:
                    gain += scores[item][rest[j]]
                    if j:
                        gain -= scores[rest[j - 1]][rest[j]]
                if gain - loss > best_gain:
                    best_gain, move = gain - loss, (i, j)
        if move is None:
            break
        i, j = move
        path.insert(j, path.pop(i))
    return path


def _search(scores: Matrix, locked: bool):
    positions = range(len(scores))
    ranked = [sorted(positions, key=row.__getitem__, reverse=True) for row in scores]
    winner = list(positions)
    value = _total(winner, scores)
    # Try every possible first free position, breaking ties by the input order.
    for seed in positions[int(locked) :]:
        path = [0, seed] if locked else [seed]
        used = set(path)
        while len(path) < len(scores):
            step = next(i for i in ranked[path[-1]] if i not in used)
            path.append(step)
            used.add(step)
        candidate = _total(path, scores)
        if candidate > value:
            winner, value = path, candidate
    return _improve(winner, scores, locked)


def sequence(
    ids: Sequence[int],
    scores: Matrix,
    *,
    preserve: bool = False,
    lock_first: bool = False,
    cutoff: int = DEFAULT_CUTOFF,
) -> Order:
    """Rows and columns follow input positions. Return distinct occurrence IDs."""
    n = len(ids)
    if not 2 <= n <= MAX_ENTRIES or len(set(ids)) != n:
        raise ValueError(f"Use 2 to {MAX_ENTRIES} distinct playlist occurrence IDs.")
    if not isinstance(cutoff, int) or not 2 <= cutoff <= MAX_CUTOFF:
        raise ValueError(f"Set the exact search cutoff between 2 and {MAX_CUTOFF}.")
    if len(scores) != n or any(len(row) != n for row in scores):
        raise ValueError("Provide one row and column per occurrence.")
    if any(not isfinite(s) or not 0 <= s <= 100 for row in scores for s in row):
        raise ValueError("Use finite scores from 0 to 100.")

    baseline = _total(range(n), scores)
    if preserve:
        return Order(tuple(ids), baseline, baseline, "preserved")
    if n <= cutoff:
        path = _exact(scores, lock_first)
        method = "exact"
    else:
        path = _search(scores, lock_first)
        method = "heuristic"
    total = _total(path, scores)
    if total <= baseline:
        return Order(tuple(ids), baseline, baseline, method)
    return Order(tuple(ids[i] for i in path), baseline, total, method)
