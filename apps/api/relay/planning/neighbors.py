"""Optimize transition choices with the remaining source time as a constraint."""

from collections.abc import Callable
from functools import cache
from itertools import pairwise
from math import fsum

from ..audio import RATE
from ..audio.mix import Transition
from ..audio.stretch import RAMP

Options = Callable[[int, int], tuple[Transition, ...]]
MIN_GAP = RATE // 20  # Leave 50 ms for native splices and sample rounding.


class OverlapError(ValueError):
    """No legal combination fits the current order."""


def start(t: Transition) -> int:
    """First source sample needed on the outgoing track, including any ramp."""
    ramp = RAMP * (1 + t.rate_a) / 2 if t.tempo else 0
    return round((t.exit - ramp) * RATE)


def finish(t: Transition) -> int:
    """Exclusive source end on the incoming track, including any ramp."""
    ramp = RAMP * (1 + t.rate_b) / 2 if t.tempo else 0
    return round((t.entry + t.overlap * t.rate_b + ramp) * RATE)


def fits(incoming: Transition, outgoing: Transition) -> bool:
    # Legacy ramps can touch, but two unwarped blends must never consume a
    # whole track. Adaptive plans always leave room outside both ramps.
    gap = start(outgoing) - finish(incoming)
    if incoming.technique == outgoing.technique == "legacy" and (incoming.tempo or outgoing.tempo):
        return gap >= 0
    return gap >= MIN_GAP


def safe_retries(chosen, alternatives, previous=None, following=None):
    """Split spare space so two independently retried neighbors cannot collide."""
    earliest = (finish(previous) + start(chosen) + MIN_GAP) // 2 if previous else 0
    latest = (finish(chosen) + start(following) - MIN_GAP) // 2 if following else float("inf")
    return tuple(
        t
        for t in alternatives
        if t.candidate_id != chosen.candidate_id and start(t) >= earliest and finish(t) <= latest
    )


def choose_transitions(order, options: Options):
    """Layered dynamic program over the candidates in a fixed order."""
    paths = [(0.0, ())]
    for pos, (left, right) in enumerate(pairwise(order)):
        layer = []
        for t in options(left, right):
            prefix = next((p for p in paths if not p[1] or fits(p[1][-1], t)), None)
            if prefix is not None:
                layer.append((prefix[0] + t.score.heuristic_out_of_100, (*prefix[1], t)))
        if not layer:
            raise OverlapError(
                f"Transitions {pos} and {pos + 1} overlap on track {pos + 1}. "
                "Shorten the fade or move the cues further apart."
            )
        paths = sorted(layer, key=lambda p: -p[0])
    edges = paths[0][1]
    adjusted = sum(
        t.candidate_id != options(i, j)[0].candidate_id
        for t, (i, j) in zip(edges, pairwise(order), strict=True)
    )
    return edges, fsum(t.score.heuristic_out_of_100 for t in edges), adjusted


def joint_order(ids, options: Options, locked: bool, progress):
    """Exact open path over feasible blends when the best pairwise path conflicts.

    For each suffix keep only non-dominated (score, first usable sample)
    choices. A later start at equal or higher score fits every predecessor
    that the earlier start fits.
    """

    @cache
    def frontier(last, remaining):
        if not remaining:
            return ((0.0, float("inf"), (last,)),)
        points = []
        bits = remaining
        while bits:
            bit = bits & -bits
            bits ^= bit
            other = ids[bit.bit_length() - 1]
            children = frontier(other, remaining ^ bit)
            for t in options(last, other):
                end = finish(t)
                child = next((p for p in children if end + MIN_GAP <= p[1]), None)
                if child:
                    points.append(
                        (t.score.heuristic_out_of_100 + child[0], start(t), (last, *child[2]))
                    )
        best = []
        for point in sorted(points, key=lambda p: (-p[0], -p[1])):
            if not best or point[1] > best[-1][1]:
                best.append(point)
        return tuple(best)

    full = (1 << len(ids)) - 1
    result = []
    for i, first in enumerate(ids[:1] if locked else ids):
        progress("Checking plans for adjacent transitions")
        result.extend(frontier(first, full ^ (1 << i)))
    frontier.cache_clear()
    return max(result, key=lambda p: p[0])[2] if result else ids
