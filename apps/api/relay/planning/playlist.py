"""Score playlist occurrences, then check source time shared by neighboring blends."""

from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import pairwise
from math import fsum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..audio.analysis import Analysis
from ..audio.mix import ENGINE, Transition, fallback, plan
from ..audio.stretch import RAMP
from .score import DEFAULT_WEIGHTS
from .sequence import MAX_ENTRIES, sequence


class Occurrence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: int = Field(ge=0, le=2**53 - 1)
    source: int = Field(ge=0, lt=MAX_ENTRIES)


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    analysis_id: UUID
    entries: list[Occurrence] = Field(min_length=2, max_length=MAX_ENTRIES)
    preserve: bool = True
    lock_first: bool = False
    tolerance: float = Field(default=0.03, ge=0, le=0.05)

    @model_validator(mode="after")
    def distinct(self):
        if len({e.id for e in self.entries}) != len(self.entries):
            raise ValueError("Each playlist position needs a distinct ID.")
        return self


@dataclass(frozen=True)
class Source:
    analysis: Analysis
    duration: float


def fits(incoming: Transition, outgoing: Transition) -> bool:
    """Both overlaps and their tempo ramps must fit on the middle source clock."""
    finish = incoming.entry + incoming.overlap * incoming.rate_b
    start = outgoing.exit
    if incoming.tempo:
        finish += RAMP * (1 + incoming.rate_b) / 2
    if outgoing.tempo:
        start -= RAMP * (1 + outgoing.rate_a) / 2
    return finish <= start


def build_plan(request: PlanRequest, sources: list[Source], cutoff: int, progress):
    entries = request.entries
    by_id = {e.id: e.source for e in entries}
    ids = tuple(by_id)

    @lru_cache(maxsize=2048)
    def edge(i, j):
        a, b = sources[i], sources[j]
        return plan(a.analysis, b.analysis, a.duration, b.duration, request.tolerance)

    def safe_path(order):
        transitions = []
        adjusted = 0
        for left, right in pairwise(order):
            i, j = by_id[left], by_id[right]
            transition = edge(i, j)
            if transitions and not fits(transitions[-1], transition):
                # Automatic blends leave CONTEXT after the incoming span.
                # Returning to the natural end leaves room for a short fade.
                a, b = sources[i], sources[j]
                transition = fallback(
                    a.analysis,
                    b.analysis,
                    a.duration,
                    0,
                    "Keeping a short fade so both transitions fit this track.",
                    DEFAULT_WEIGHTS,
                )
                if not fits(transitions[-1], transition):
                    raise ValueError("Adjacent blends overlap. Choose a longer middle track.")
                adjusted += 1
            transitions.append(transition)
        total = fsum(t.score.heuristic_out_of_100 for t in transitions)
        return transitions, total, adjusted

    baseline = safe_path(ids)
    chosen = baseline
    order, method = ids, "preserved"
    if not request.preserve:
        scores = []
        for pos, a in enumerate(entries):
            progress(f"Scoring transitions · {pos + 1} of {len(entries)}")
            scores.append(
                [
                    0.0 if a.id == b.id else edge(a.source, b.source).score.heuristic_out_of_100
                    for b in entries
                ]
            )
        progress("Choosing playlist order")
        result = sequence(ids, scores, lock_first=request.lock_first, cutoff=cutoff)
        candidate = safe_path(result.order)
        method = result.method
        if candidate[1] > baseline[1]:
            chosen, order = candidate, result.order
    edges, total, adjusted = chosen
    return {
        "version": ENGINE,
        "order": order,
        "sources": [by_id[i] for i in order],
        "edges": [asdict(t) for t in edges],
        "baseline": baseline[1],
        "total": total,
        "method": method,
        "adjusted": adjusted,
    }
