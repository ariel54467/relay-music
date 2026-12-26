"""Score playlist occurrences, then check source time shared by neighboring blends."""

from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from itertools import pairwise
from math import fsum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..audio.analysis import Analysis
from ..audio.mix import ENGINE, fallback, plan
from .adaptive import ranked
from .neighbors import OverlapError, choose_transitions, fits, joint_order
from .score import DEFAULT_WEIGHTS
from .sequence import MAX_ENTRIES, sequence
from .settings import Blend, CueSettings


class Occurrence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: int = Field(ge=0, le=2**53 - 1)
    source: int = Field(ge=0, lt=MAX_ENTRIES)


class PlanRequest(Blend):
    analysis_id: UUID
    entries: list[Occurrence] = Field(min_length=2, max_length=MAX_ENTRIES)
    preserve: bool = True
    lock_first: bool = False
    edits: dict[int, CueSettings] = Field(default_factory=dict, max_length=MAX_ENTRIES - 1)

    @model_validator(mode="after")
    def distinct(self):
        if len({e.id for e in self.entries}) != len(self.entries):
            raise ValueError("Each playlist position needs a distinct ID.")
        if self.edits and not self.preserve:
            raise ValueError("Keep the order when applying individual cue edits.")
        if self.edits.keys() - {e.id for e in self.entries[:-1]}:
            raise ValueError("Each edit must reference an outgoing occurrence.")
        return self


@dataclass(frozen=True)
class Source:
    analysis: Analysis
    duration: float


def build_plan(request: PlanRequest, sources: list[Source], cutoff: int, progress):
    entries = request.entries
    by_id = {e.id: e.source for e in entries}
    ids = tuple(by_id)

    adaptive = request.adaptive or any(e.adaptive for e in request.edits.values())
    defaults = CueSettings(**request.defaults())

    @lru_cache(maxsize=512)
    def choices(i, j, edit):
        a, b = sources[i], sources[j]
        settings = request.edits[edit] if edit is not None else defaults
        args = (a.analysis, b.analysis, a.duration, b.duration)
        if not settings.adaptive:
            return (plan(*args, **settings.legacy_controls()),)
        items = ranked(*args, settings, outgoing_id=str(i), incoming_id=str(j))
        if settings.candidate or settings.fade:
            return items[:1]
        if settings.pinned:
            # An explicit length/technique may use a different tempo, never
            # silently change a user's edit just to squeeze in a neighbor.
            allowed = tuple(
                t
                for t in items
                if (not settings.bars or t.bars == settings.bars)
                and (
                    settings.technique in ("auto", t.technique)
                    or (settings.technique == "auto_dj" and t.technique == "dj")
                )
            )
            return allowed or items[:1]
        return items

    def options(left, right):
        return choices(by_id[left], by_id[right], left if left in request.edits else None)

    def safe_path(order):
        if adaptive:
            return choose_transitions(order, options)
        transitions = []
        adjusted = 0
        for pos, (left, right) in enumerate(pairwise(order)):
            i, j = by_id[left], by_id[right]
            transition = options(left, right)[0]
            if transitions and not fits(transitions[-1], transition):
                if left in request.edits or order[pos - 1] in request.edits:
                    raise ValueError(
                        f"Transitions {pos} and {pos + 1} overlap on track {pos + 1}. "
                        "Shorten the fade or move the cues further apart."
                    )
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

    progress("Checking adjacent blends")
    baseline = safe_path(ids)
    chosen = baseline
    order, method = ids, "preserved"
    if not request.preserve:
        scores = []
        for pos, a in enumerate(entries):
            progress(f"Scoring transitions · {pos + 1} of {len(entries)}")
            scores.append(
                [
                    0.0 if a.id == b.id else options(a.id, b.id)[0].score.heuristic_out_of_100
                    for b in entries
                ]
            )
        progress("Choosing playlist order")
        result = sequence(ids, scores, lock_first=request.lock_first, cutoff=cutoff)
        proposed = result.order
        try:
            candidate = safe_path(proposed)
        except OverlapError:
            # Fixed durations can fit the input order but not the pairwise optimum.
            candidate, proposed = baseline, ids
        method = result.method
        if adaptive and method == "exact" and candidate[1] < result.total - 1e-10:
            proposed = joint_order(ids, options, request.lock_first, progress)
            candidate = safe_path(proposed)
        if candidate[1] > baseline[1]:
            chosen, order = candidate, proposed
    edges, total, adjusted = chosen
    if adaptive:
        edges = [
            replace(t, outgoing_id=str(i), incoming_id=str(j))
            for t, (i, j) in zip(edges, pairwise(order), strict=True)
        ]
    return {
        "version": ENGINE,
        "order": order,
        "sources": [by_id[i] for i in order],
        "edges": [asdict(t) for t in edges],
        "edits": {str(key): value.model_dump() for key, value in request.edits.items()},
        "baseline": baseline[1],
        "total": total,
        "method": method,
        "adjusted": adjusted,
    }
