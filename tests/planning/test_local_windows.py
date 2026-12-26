"""Generated tones and explicitly annotated test data, never preference labels."""

from dataclasses import asdict, replace
from itertools import pairwise
from json import dumps

import numpy as np
import pytest
from pydantic import TypeAdapter
from relay.audio.analysis import ANALYSIS_RATE, Analysis, Section, section
from relay.audio.cues import Candidate
from relay.planning.adaptive import ranked
from relay.planning.adaptive_score import DEFAULT_ADAPTIVE_WEIGHTS, AdaptiveWeights, evaluate
from relay.planning.settings import CueSettings


def tones(pitches, seconds=4):
    t = np.arange(seconds * ANALYSIS_RATE) / ANALYSIS_RATE
    return np.asarray(sum(0.07 * np.sin(2 * np.pi * hz * t) for hz in pitches), dtype="float32")


@pytest.fixture(scope="module")
def chord():
    return section(tones([261.63, 329.63, 392], 8), 0)


OVERLAP = Candidate(0, 4, 0, None, 0, 0, 0, 4)


def annotate(base, **fields):
    frames = tuple(replace(f, **fields) for f in base.features.frames)
    return replace(base, features=replace(base.features, frames=frames))


def test_auto_dj_uses_middle_section_on_original_clock_and_respects_manual_cues(chord):
    # A 180 s track with no beat grid and an acoustic change at 80 + 36 s.
    first = tones([220, 330, 440], 36)
    middle = section(np.r_[first, tones([880, 1320, 1760], 36) * 0.15], 80)
    intro = section(first, 0)
    a = Analysis(intro, chord, 0, 180, middle=middle)
    b = Analysis(intro, intro, 0, 36)

    def choose(track, **kwargs):
        return ranked(
            track,
            b,
            track.end,
            b.end,
            CueSettings(adaptive=True, **kwargs),
            outgoing_id="a",
            incoming_id="b",
        )[0]

    p = choose(a, technique="auto_dj")
    assert p.section_model == "sections-2" and 0 <= p.section_score <= 1
    assert p.auto_dj and p.end == pytest.approx(116, abs=0.5)
    assert p.skipped_out == pytest.approx(180 - p.end)
    assert p.exit == p.end - p.overlap and p.entry == 0
    assert choose(a, technique="auto_dj", candidate=p.candidate_id) == p
    assert choose(a, technique="auto_dj", end=169).end == 169
    normal = choose(a, technique="dj")
    assert normal.end == 180 and normal.section_model is None
    assert choose(replace(a, middle=None), technique="auto_dj").end == 180
    assert choose(replace(a, end=24), technique="auto_dj").end == 24


def test_auto_dj_ignores_one_loud_hit_without_a_grid(chord):
    from relay.planning.adaptive import _auto_exits

    frame = replace(chord.features.frames[3], rms=0.01, confidence=1)
    frames = [frame] * 120
    frames[76] = replace(frame, rms=0.9)
    s = Section(None, [], [], features=replace(chord.features, frames=tuple(frames), seconds=60))
    track = Analysis(s, s, 0, 60)
    assert _auto_exits(track, s) == []
    frames[80:] = [replace(frame, rms=0.08)] * 40
    changed = replace(s, features=replace(s.features, frames=tuple(frames)))
    assert _auto_exits(track, changed)[0][0] == 40


def test_auto_dj_scores_distinct_exits_and_can_recall_an_alternative(chord):
    frame = replace(chord.features.frames[3], confidence=1)
    features = replace(chord.features, frames=(frame,) * 120, seconds=60)
    beats = [i / 2 for i in range(120)]
    grid = Section(120, beats, beats[::4], 1, 1, 1, supported=[True] * 120, features=features)
    source = Analysis(grid, grid, 0, 60)

    def options(candidate=None):
        return ranked(
            source,
            source,
            60,
            60,
            CueSettings(adaptive=True, technique="auto_dj", candidate=candidate),
            outgoing_id="a",
            incoming_id="b",
        )

    choices = options()
    ends = sorted({p.end for p in choices if p.technique == "dj"})
    assert len(ends) == 3 and all(b - a >= 4 for a, b in pairwise(ends))
    assert choices[0].end in (32, 48)
    assert choices[0].bars in (8, 16)
    alternative = next(p for p in choices if p.end != choices[0].end)
    assert options(alternative.candidate_id)[0] == alternative
    assert {p.entry for p in choices if p.tempo} == {0, 2, 4}
    assert choices[0].entry == 0


def test_arrival_detects_a_drop_and_abstains_outside_analysis(chord):
    from relay.planning.adaptive import _arrival

    frame = replace(chord.features.frames[3], rms=0.1)
    frames = (frame,) * 8 + (replace(frame, rms=0.001),) * 8
    intro = replace(chord, features=replace(chord.features, frames=frames), offset=3)
    assert _arrival(intro, 7) == pytest.approx(-40)
    assert _arrival(intro, 10) is None
    assert _arrival(replace(intro, features=None), 7) is None


def test_exact_source_windows_and_cached_roundtrip(chord):
    changes = np.r_[tones([261.63, 329.63, 392]), 0.5 * tones([293.66, 369.99, 440])]
    out = section(changes, 80)
    early = evaluate(out, chord, replace(OVERLAP, exit=80, end=84), "native", 1, 1)
    late_cue = replace(OVERLAP, exit=84, end=88)
    late = evaluate(out, chord, late_cue, "native", 1, 1)
    assert early.local_keys[0]["name"] == "C major"
    assert late.local_keys[0]["name"] == "D major"
    for name in ("harmony", "energy", "loudness", "timbre"):
        assert early.components[name] > late.components[name]
    assert all(sum(row) == pytest.approx(1) for row in late.bands)
    assert late.components["loudness"] == pytest.approx(np.exp(-6.02 / 6), abs=0.1)
    assert late.status["vocal"] == late.status["emotion"] == late.status["rhythm"] == "missing"
    assert late.status["phrase"] == "inapplicable"
    assert out.features.window(4, 8) is out.features.window(4, 8)
    codec = TypeAdapter(Section)
    restored = codec.validate_json(codec.dump_json(out))
    assert evaluate(restored, chord, late_cue, "native", 1, 1) == late
    dumps(asdict(late), allow_nan=False)


def test_bass_does_not_imply_a_key_and_filters_need_evidence():
    bass = section(tones([55, 82.41, 110], 8), 0)
    untreated = evaluate(bass, bass, OVERLAP, "beat", 1, 1)
    swap = evaluate(bass, bass, OVERLAP, "bass", 1, 1)
    assert untreated.local_keys == [None, None]
    assert untreated.status["harmony"] == "missing"
    assert swap.bands[0][0] > 0.95
    assert swap.heuristic_out_of_100 > untreated.heuristic_out_of_100
    high = section(tones([440, 660, 880], 8), 0)
    normal = evaluate(high, high, OVERLAP, "beat", 1, 1)
    for technique in ("bass", "eq"):
        filtered = evaluate(high, high, OVERLAP, technique, 1, 1)
        assert filtered.heuristic_out_of_100 < normal.heuristic_out_of_100
    low_mid = section(tones([196, 220, 247], 8), 0)
    eq = evaluate(low_mid, low_mid, OVERLAP, "eq", 1, 1)
    flat = evaluate(low_mid, low_mid, OVERLAP, "beat", 1, 1)
    assert eq.heuristic_out_of_100 > flat.heuristic_out_of_100


def test_annotated_vocal_conflict_is_independent_of_weights(chord):
    singing = annotate(chord, vocal=1, vocal_confidence=0.9)
    instruments = annotate(chord, vocal=0, vocal_confidence=0.9)
    mixed = evaluate(singing, instruments, OVERLAP, "native", 1, 1)
    clash = evaluate(singing, singing, OVERLAP, "native", 1, 1, AdaptiveWeights(vocal=0))
    assert mixed.components["vocal"] == 1 and not mixed.conflicts
    assert clash.components["vocal"] == 0 and clash.conflicts
    tentative = annotate(chord, vocal=1, vocal_confidence=0.2)
    weak = evaluate(tentative, singing, OVERLAP, "native", 1, 1)
    assert weak.status["vocal"] == "low" and not weak.conflicts
    cut = evaluate(singing, singing, replace(OVERLAP, exit=4, incoming_span=0), "cut", 1, 1)
    assert cut.status["vocal"] == cut.status["frequency"] == "inapplicable"
    assert not cut.conflicts and cut.heuristic_out_of_100 < mixed.heuristic_out_of_100


def test_automatic_ambient_requires_sparse_evidence_and_vocals_can_veto(chord):
    def automatic(s):
        a = Analysis(s, s, 0, 8)
        return ranked(
            a,
            a,
            8,
            8,
            CueSettings(adaptive=True),
            outgoing_id="a",
            incoming_id="b",
            weights=AdaptiveWeights(vocal=0),
        )

    assert any(t.technique == "ambient" for t in automatic(annotate(chord, attacks=0)))
    assert not any(t.technique == "ambient" for t in automatic(annotate(chord, attacks=2)))
    options = automatic(annotate(chord, vocal=1, vocal_confidence=1))
    assert len(options) == 1 and options[0].technique == "cut"
    assert "vocal" in options[0].fallback_reason


def test_tentative_structural_cue_and_processing_penalties():
    dark, bright = tones([55]) * 0.2, tones([440, 660, 880])

    def grid(signal):
        return replace(
            section(signal, 0),
            bpm=120,
            phase_confidence=1,
            bar_confidence=1,
            tempo_confidence=1,
            observed=np.arange(0, 8, 0.5).tolist(),
        )

    a, b = grid(np.r_[dark, bright]), grid(np.r_[bright, dark])
    cue = replace(OVERLAP, exit=4, end=8, support=1)
    base = evaluate(a, b, cue, "beat", 1, 1)
    phrase = evaluate(a, b, cue, "phrase", 1, 1)
    assert phrase.structural > 0.5
    assert phrase.heuristic_out_of_100 > base.heuristic_out_of_100
    stretched = evaluate(a, b, cue, "beat", 1.03, 1.03)
    assert stretched.penalties["stretch"] > 0
    assert stretched.heuristic_out_of_100 < base.heuristic_out_of_100
    edited = evaluate(a, b, replace(cue, skipped_in=5), "beat", 1, 1)
    assert (
        edited.penalties["content"] > 0 and edited.heuristic_out_of_100 < base.heuristic_out_of_100
    )
    variable = replace(b, observed=[0, 0.5, 1.0, 1.5, 2, 2.6, 3.2, 3.8])
    drifting = evaluate(a, variable, cue, "beat", 1, 1)
    assert drifting.confidence["rhythm"] < base.confidence["rhythm"]
    assert drifting.components["rhythm"] < base.components["rhythm"]


def test_partial_or_missing_evidence(chord):
    ambiguous = annotate(chord, chroma=(1 / 12,) * 12)
    assert evaluate(ambiguous, chord, OVERLAP, "native", 1, 1).status["harmony"] == "missing"
    partial = replace(OVERLAP, exit=-0.1)
    score = evaluate(chord, chord, partial, "native", 1, 1)
    assert score.coverage == score.heuristic_out_of_100 == 0
    assert not score.bands
    expected = [0.20, 0.20, 0.15, 0.15, 0.10, 0.08, 0.05, 0.04, 0.03]
    assert list(vars(DEFAULT_ADAPTIVE_WEIGHTS).values()) == expected
    for invalid in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            AdaptiveWeights(invalid, *([0] * 8))
