"""Search complete bar regions near the two natural boundaries."""

from dataclasses import dataclass
from math import isfinite

from .analysis import Analysis, Section
from .stretch import CONTEXT

WINDOW = 30.0
BEATS = 16
SNAP = 0.025
EDIT_EPSILON = 0.012
FADE = 1.2


@dataclass(frozen=True)
class Candidate:
    exit: float
    end: float
    entry: float
    support: float | None  # Native fades have no aligned phrase.
    sustain: float
    skipped_out: float
    skipped_in: float
    incoming_span: float


def validate(length_a, length_b, end, entry, tolerance):
    if not isfinite(tolerance) or not 0 <= tolerance <= 0.05:
        raise ValueError("Set a tempo limit between 0% and 5%.")
    if end is not None and not max(length_a - WINDOW, CONTEXT + FADE) <= end <= length_a:
        raise ValueError("Choose an outgoing end within the final 30 s with room for a fade.")
    if entry is not None and not 0 <= entry <= min(WINDOW, length_b - CONTEXT - FADE):
        raise ValueError("Choose an incoming start within the first 30 s with room for a fade.")


def regions(section: Section, length: float, edge: float, outgoing: bool, *, bars=4, window=WINDOW):
    if not section.bpm or not isfinite(section.bpm) or section.bpm <= 0:
        return
    beats = bars * 4
    span = beats * 60 / section.bpm
    positions = {t: i for i, t in enumerate(section.beats)}
    for bar in section.bars:
        point = bar + span if outgoing else bar
        if outgoing:
            if bar < max(length - window, CONTEXT) or point > length + SNAP:
                continue
            if abs(point - length) <= SNAP:
                point = length
        else:
            if abs(point - edge) <= SNAP:
                point = edge
            if point + span > min(window + SNAP, length - CONTEXT):
                continue
        first = positions.get(bar)
        if first is None or first + beats > len(section.beats):
            continue
        frames = slice(first, first + beats)
        support = sum(section.supported[frames]) / beats if section.supported else 1.0
        if support < 0.875:
            continue
        sustain = sum(section.sustain[frames]) / beats
        yield bar, point, support, sustain, span


def candidates(
    a: Analysis, b: Analysis, length_a: float, length_b: float, *, bars=4, window=WINDOW
):
    """Rank legal edits, keeping musical skips as the primary cost."""
    tails = list(regions(a.outro, length_a, a.end, True, bars=bars, window=window))
    heads = list(regions(b.intro, length_b, b.start, False, bars=bars, window=window))
    pairs = [
        Candidate(
            bar,
            end,
            entry,
            min(sa, sb),
            ea * eb,
            max(0, a.end - end),
            max(0, entry - b.start),
            span,
        )
        for bar, end, sa, ea, _ in tails
        for _, entry, sb, eb, span in heads
    ]
    return sorted(
        pairs,
        key=lambda c: (
            c.skipped_out + c.skipped_in,
            -c.support,
            c.sustain,
            length_a - c.end + c.entry,
        ),
    )


def eligible(cue: Candidate, b: Analysis, end=None, entry=None) -> bool:
    # Automatic mode may trim quiet samples. A deliberate edit may remove music.
    tail = cue.skipped_out == 0 if end is None else abs(cue.end - end) <= EDIT_EPSILON
    head = cue.entry == b.start if entry is None else abs(cue.entry - entry) <= EDIT_EPSILON
    return tail and head
