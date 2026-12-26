"""Rank real source windows before committing to a directed transition."""

from dataclasses import replace
from math import isfinite, log10

from ..audio import boundary_model, dj, stretch
from ..audio.analysis import ADAPTIVE_WINDOW, Analysis, Section
from ..audio.cues import EDIT_EPSILON, FADE, SNAP, Candidate, regions, validate
from ..audio.features import BIN_SECONDS
from ..audio.mix import Transition
from .adaptive_score import DEFAULT_ADAPTIVE_WEIGHTS, AdaptiveWeights, evaluate
from .settings import BAR_COUNTS, SYNC, CueSettings

METHODS = {
    "dj": "Three-band DJ mix",
    "beat": "Beat-matched crossfade",
    "phrase": "Phrase-aligned crossfade",
    "bass": "Bass swap",
    "eq": "Frequency-aware EQ",
    "ambient": "Ambient blend",
    "native": "Native-tempo fade",
    "cut": "Clean cut",
}
ENVELOPES = {"phrase": "smoothstep", "ambient": "linear", "cut": "declick", "dj": "three-band"}
FILTERS = {
    "dj": {"cutoff_hz": dj.LOW, "high_hz": dj.HIGH},
    "bass": {"cutoff_hz": 150.0, "depth_db": -12.0},
    "eq": {"cutoff_hz": 300.0, "depth_db": -5.0},
}


def _steady(s: Section):
    return (
        s.bpm
        and isfinite(s.bpm)
        and s.bpm > 0
        and s.tempo_confidence >= 0.85
        and s.phase_confidence >= 0.68
        and s.bar_confidence >= 0.18
        and not s.ambiguous
        and len(s.supported) == len(s.beats)
    )


def targets(out: Section, intro: Section, tolerance: float):
    """Compare a shared rate and targets that leave one source closer to native."""
    if not _steady(out) or not _steady(intro):
        return (), "Beat spacing, downbeats or pulse subdivision are uncertain."
    a, b = out.bpm, intro.bpm
    if 1.9 <= max(a, b) / min(a, b) <= 2.1:
        return (), "Possible half or double tempo."
    lo = max(a, b) * (1 - tolerance)
    hi = min(a, b) * (1 + tolerance)
    if lo > hi:
        return (), "No shared tempo fits both stretch limits."
    if a != b and not stretch.available():
        return (), "Pitch-preserving stretching is unavailable."
    proposals = ((a + b) / 2, a, b)
    return tuple(dict.fromkeys(min(hi, max(lo, t)) for t in proposals)), None


def _windows(a, b, length_a, length_b, settings, out, intro, bars):
    # Reject destructive automatic cues *before* forming a Cartesian product.
    tails = regions(out, length_a, a.end, True, bars=bars, window=ADAPTIVE_WINDOW)
    heads = regions(intro, length_b, b.start, False, bars=bars, window=ADAPTIVE_WINDOW)
    starts = []
    for _, point, support, sustain, span in heads:
        start = b.start if settings.entry is None else settings.entry
        if abs(point - start) > EDIT_EPSILON or start + span > length_b - stretch.CONTEXT:
            continue
        starts.append((start, support, sustain, span))
    for bar, point, support, sustain, span in tails:
        if settings.end is None:
            if point < a.end:
                if a.end - point > SNAP:
                    continue
                point = a.end
            stop = point
        else:
            stop = settings.end
            if abs(point - stop) > EDIT_EPSILON:
                continue
        # Anchor to the retained end and require a full span near the downbeat.
        if abs(stop - bar - span) > SNAP or stop - span < stretch.CONTEXT:
            continue
        for start, other, power, incoming_span in starts:
            yield Candidate(
                stop - span,
                stop,
                start,
                min(support, other),
                sustain * power,
                max(0, a.end - stop),
                max(0, start - b.start),
                incoming_span,
            )


def _reason(technique, bars, seconds, support):
    if technique == "dj":
        timing = f"{bars} bars at a shared tempo" if bars else f"{seconds:g} s at native tempos"
        return f"{timing}. Treble enters first. The melody and bass hand over separately."
    if technique == "cut":
        return "A short declick ramp joins the tracks without superimposing them."
    if technique == "ambient":
        return f"A {seconds:g} s linear blend keeps both tempos unchanged."
    if technique == "native":
        return f"A {seconds:g} s fade keeps both tempos unchanged."
    details = {
        "beat": "Equal-power gains follow the shared beat grid.",
        "phrase": "Changes in sound near both blend edges suggest phrase boundaries.",
        "bass": "The low frequencies hand over around the middle of the blend.",
        "eq": "A low-frequency cut reduces competition during the overlap.",
    }
    evidence = (
        "Both tracks have an attack at every estimated beat"
        if support == 1
        else f"Beat support reaches {support:.1%} on the weaker track"
    )
    return f"{evidence} across {bars} bars. " + details[technique]


def _rank(t):
    return (
        -t.score.heuristic_out_of_100,
        t.skipped_in + t.skipped_out,
        max(abs(t.rate_a - 1), abs(t.rate_b - 1)),
        bool(t.eq),
        t.overlap,
        t.entry,
        -t.end,
    )


def _sparse(section, start, stop):
    if not section.features:
        return False
    region = section.features.window(start - section.offset, stop - section.offset)
    return region is not None and region.confidence >= 0.6 and region.density < 1


def _auto_exits(a, section):
    """Shortlist distinct internal boundaries on the untrimmed source clock."""
    frames = section.features.frames if section.features else ()
    duration = a.end - a.start
    if not frames or duration < 30:
        return []
    center = a.start + 0.62 * duration
    lo = max(a.start + max(18, 0.5 * duration), section.offset + 10)
    hi = min(a.end - max(6, 0.2 * duration), section.offset + len(frames) * BIN_SECONDS - 2)
    grid = _steady(section)
    intro = a.adaptive_intro or a.intro
    # The middle analysis may start partway through a phrase. Only project
    # the opening grid when both tempo estimates and bar phases agree.
    anchor = None
    if grid and _steady(intro) and intro.bars and abs(intro.bpm / section.bpm - 1) < 0.002:
        anchor = intro.bars[0]
    if grid:
        supported = {t for t, ok in zip(section.beats, section.supported) if ok}
        points = (bar for bar in section.bars if bar in supported)
    else:
        points = (section.offset + i * BIN_SECONDS for i in range(len(frames)))
    options = []
    for point in points:
        if not lo <= point <= hi:
            continue
        index = round((point - section.offset) / BIN_SECONDS)
        near = section.features.boundary_change(index)
        wide = section.features.boundary_change(index, 12)
        if near is None or wide is None:
            continue
        # A transient can dominate one short window. Require support at
        # both scales, particularly without reliable downbeats.
        change = min(near, wide)
        if not grid and change < 0.2:
            continue
        # The model learned to compare bars. On a dense half-second clock,
        # first localize the acoustic peak so a nearby fill cannot shift it.
        if not grid and any(
            (section.features.boundary_change(i) or 0) > near for i in (index - 1, index + 1)
        ):
            continue
        # A quiet hole is a poor place to start six seconds of shared audio.
        if min(f.rms for f in frames[index - 12 : index]) < 0.0001:
            continue
        phrase = False
        if anchor is not None:
            bars = (point - anchor) * intro.bpm / 240
            phrase = abs(bars - round(bars / 8) * 8) < 0.08
        # The classifier only ranks points already admitted by the cue rules.
        learned = section.features.section_score(index)
        strength = boundary_model.combine(change, learned)
        merit = strength + 0.12 * phrase - 0.3 * abs(point - center) / duration
        options.append((merit, point, phrase, strength, learned))
    selected = []
    separation = 480 / section.bpm if grid else 4
    for _, point, phrase, strength, learned in sorted(options, reverse=True):
        if all(abs(point - other[0]) >= separation - SNAP for other in selected):
            selected.append((point, phrase, strength, learned))
            if len(selected) == 3:
                break
    return selected


def _arrival(section, end):
    """Relative level of the first two seconds after the incoming track takes over."""
    features = section.features
    if not features or not features.frames:
        return None
    index = round((end - section.offset) / BIN_SECONDS)
    if index < 4 or index + 4 > len(features.frames):
        return None
    before = sum(f.rms**2 for f in features.frames[index - 4 : index])
    after = sum(f.rms**2 for f in features.frames[index : index + 4])
    if before < 4e-8:
        return None
    return 10 * log10(max(4e-12, after) / before)


def _auto_score(item, phrase, change, arrival, skipped):
    # Keep the incoming track's actual compatibility score decisive. Bound
    # the structural adjustment and expose its factors in the score details.
    penalties = {
        "weak_boundary": 0.08 * (1 - min(change / 0.4, 1)),
        "off_phrase_grid": 0.0 if phrase else 0.04,
        "short_phrase": 0.03 if item.bars in (2, 4) else 0.0,
        "incoming_drop": min(0.18, max(0, -(arrival or 0) - 6) / 60),
        "opening_trim": min(0.04, skipped * 0.01),
    }
    score = item.score
    return replace(
        score,
        heuristic_out_of_100=score.heuristic_out_of_100 * (1 - sum(penalties.values())),
        penalties={**score.penalties, **penalties},
    )


def ranked(
    a: Analysis,
    b: Analysis,
    length_a: float,
    length_b: float,
    settings: CueSettings,
    *,
    outgoing_id: str,
    incoming_id: str,
    weights: AdaptiveWeights = DEFAULT_ADAPTIVE_WEIGHTS,
) -> tuple[Transition, ...]:
    """One best target/cue per length and technique, plus native recovery options."""
    validate(length_a, length_b, settings.end, settings.entry, settings.tolerance)
    if settings.technique == "auto_dj":
        middle = a.middle or a.adaptive_outro or a.outro
        exits = _auto_exits(a, middle) if settings.end is None else []
        controls = settings.model_copy(update={"technique": "dj", "candidate": None})

        def at(left, right, duration):
            return ranked(
                left,
                right,
                duration,
                length_b,
                controls,
                outgoing_id=outgoing_id,
                incoming_id=incoming_id,
                weights=weights,
            )

        choices = []
        intro = b.adaptive_intro or b.intro
        entries = [b.start]
        if exits and settings.entry is None and targets(middle, intro, settings.tolerance)[0]:
            # Preserve the natural opening as a choice. A later bar must earn
            # its trim through a better synchronized transition.
            entries.extend(
                [t for t in intro.bars if b.start + SNAP < t <= min(b.start + 4, b.end - 13)][:2]
            )
        for point, phrase, strength, learned in exits:
            # Score relative to the requested short edit. Preserve the real
            # skipped durations in the plan, preview and exported cue sheet.
            short = replace(a, end=point, adaptive_outro=middle)
            evidence = (
                "an estimated eight-bar boundary"
                if phrase
                else "a supported downbeat"
                if _steady(middle)
                else "a sustained change in sound"
            )
            trials = (
                candidate
                for entry in entries
                for candidate in at(short, replace(b, start=entry), point)
                if entry == b.start or candidate.tempo
            )
            for item in trials:
                if item.exit - a.start < 10:
                    continue
                arrival = _arrival(intro, item.incoming_end)
                if arrival is not None and arrival < -24:
                    continue
                skipped = max(0, item.entry - b.start)
                choices.append(
                    replace(
                        item,
                        auto_dj=True,
                        method="Auto DJ" if item.technique == "dj" else item.method,
                        candidate_id="auto-" + item.candidate_id,
                        score=_auto_score(item, phrase, strength, arrival, skipped),
                        incoming_level_change_db=arrival,
                        section_model=boundary_model.VERSION if learned is not None else None,
                        section_score=learned,
                        skipped_out=a.end - item.end,
                        skipped_in=skipped,
                        reason=f"Exit at {item.end:.2f} s on {evidence}. " + item.reason,
                    )
                )
        choices.sort(key=lambda t: (t.technique != "dj", _rank(t)))
        if not any(t.technique == "dj" for t in choices):
            choices = list(at(a, b, length_a))
            if settings.end is None:
                choices = [
                    replace(t, reason="No suitable middle cue. " + t.reason) for t in choices
                ]
        if settings.candidate:
            choices.sort(key=lambda t: t.candidate_id != settings.candidate)
            if choices[0].candidate_id != settings.candidate:
                raise ValueError("That Auto DJ cue is no longer available. Reset the candidate.")
        return tuple(choices)
    out, intro = a.adaptive_outro or a.outro, b.adaptive_intro or b.intro
    best = {}
    conflicts = set()

    def consider(cue, technique, bars=None, target=None):
        rate_a, rate_b = (target / out.bpm, target / intro.bpm) if target else (1.0, 1.0)
        duration = bars * 240 / target if target else cue.incoming_span
        score = evaluate(out, intro, cue, technique, rate_a, rate_b, weights)
        if score.conflicts and technique != "cut":
            conflicts.update(score.conflicts)
            return
        if technique == "phrase" and (score.structural is None or score.structural < 0.50):
            return
        if technique in FILTERS and not score.bands:
            return
        key = (technique, bars or duration)
        ident = f"{technique}-{bars or 0}-{duration:.6f}-{cue.end:.6f}-{cue.entry:.6f}"
        item = Transition(
            METHODS[technique],
            _reason(technique, bars, duration, cue.support),
            duration,
            target,
            cue.exit,
            cue.entry,
            cue.end,
            cue.skipped_out,
            cue.skipped_in,
            score,
            rate_a,
            rate_b,
            technique=technique,
            bars=bars,
            candidate_id=ident,
            outgoing_id=outgoing_id,
            incoming_id=incoming_id,
            incoming_end=cue.entry + cue.incoming_span,
            gain_envelope=ENVELOPES.get(technique, "equal-power"),
            eq=FILTERS.get(technique, {}).copy(),
        )
        if key not in best or _rank(item) < _rank(best[key]):
            best[key] = item

    technique = "native" if settings.fade else settings.technique
    reason = None
    if technique in (*SYNC, "auto"):
        tempos, reason = targets(out, intro, settings.tolerance)
        if tempos:
            for bars in (settings.bars,) if settings.bars else BAR_COUNTS:
                for cue in _windows(a, b, length_a, length_b, settings, out, intro, bars):
                    for target in tempos:
                        for method in SYNC if technique == "auto" else (technique,):
                            consider(cue, method, bars, target)
            if not best:
                reason = (
                    "No supported synchronized blend fits the cues and technique."
                    if not conflicts
                    else "The measured overlaps have severe conflicts."
                )

    end = a.end if settings.end is None else settings.end
    entry = b.start if settings.entry is None else settings.entry
    if end <= a.start or entry >= b.end:
        raise ValueError("Choose cues that retain audible music on both tracks.")
    room = min(end - a.start, b.end - entry)
    # Keep fallback at the same explicit cues even when synchronization fails.
    native = [(0.0, "cut")]
    if technique != "cut":
        if not best and technique in ("auto", "dj") and room >= 13 and not settings.bars:
            native.append((6.0, "dj"))
        native.append((settings.fade or FADE, "native"))
        if settings.fade is None and technique in ("auto", "native"):
            native.append((0.5, "native"))
        if technique in ("auto", "ambient") and not settings.bars:
            native.extend([(3.0, "ambient"), (6.0, "ambient")])
    for seconds, method in native:
        if seconds >= room:
            continue
        # Long unsynchronized overlaps can superimpose two unrelated pulses.
        # Require local evidence of sparse attacks for automatic ambient blends.
        if (
            method == "ambient"
            and technique == "auto"
            and not (_sparse(out, end - seconds, end) and _sparse(intro, entry, entry + seconds))
        ):
            continue
        cue = Candidate(
            end - seconds,
            end,
            entry,
            None,
            0,
            max(0, a.end - end),
            max(0, entry - b.start),
            seconds,
        )
        consider(cue, method)
    choices = sorted(best.values(), key=_rank)
    if conflicts and all(t.technique == "cut" for t in choices):
        reason = "No safe overlap. " + ". ".join(sorted(conflicts)) + "."
    # A manual request constrains the choice. Safety recovery is still
    # possible, but never let a higher score silently override the request.
    if technique != "auto" or settings.bars:

        def preferred(item):
            return item.technique == technique if technique != "auto" else item.tempo is not None

        choices.sort(key=lambda t: not preferred(t))
        if not preferred(choices[0]):
            reason = reason or "The requested blend lacks sufficient safe audio."
    if reason:
        choices = [
            replace(t, fallback_reason=reason, reason=reason + " " + t.reason) for t in choices
        ]
    if settings.candidate:
        choices.sort(key=lambda t: t.candidate_id != settings.candidate)
        if choices[0].candidate_id != settings.candidate:
            raise ValueError(
                "That alternative is no longer eligible. Reset the candidate and retry."
            )
    return tuple(choices)
