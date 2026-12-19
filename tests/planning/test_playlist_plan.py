from dataclasses import replace
from uuid import uuid4

import pytest
from relay.audio.analysis import Analysis, Section
from relay.audio.mix import plan
from relay.planning.playlist import PlanRequest, Source, build_plan, fits


def regular(seconds):
    beats = [i / 2 for i in range(seconds * 2)]
    s = Section(120, beats, beats[::4], 1, 1, 1)
    return Source(Analysis(s, s, 0, seconds), seconds)


def request(preserve=True):
    return PlanRequest(
        analysis_id=uuid4(),
        entries=[{"id": i + 20, "source": i} for i in range(3)],
        preserve=preserve,
    )


@pytest.mark.parametrize("seconds", [16, 18, 20, 32])
def test_middle_track_accounts_for_overlaps_and_ramps(seconds, monkeypatch):
    monkeypatch.setattr("relay.audio.mix.available", lambda: True)
    tracks = [regular(32), regular(seconds), regular(32)]
    result = build_plan(request(), tracks, 12, lambda _: None)
    assert result["order"] == (20, 21, 22)
    assert result["adjusted"] == int(seconds < 20)
    assert result["edges"][0]["method"] == "Beat matched"
    assert result["edges"][1]["method"] == ("Short fade" if seconds < 20 else "Beat matched")
    assert result["total"] == result["baseline"]
    result = build_plan(request(False), tracks, 12, lambda _: None)
    assert result["total"] >= result["baseline"]


def test_overlap_on_native_source_clock(monkeypatch):
    monkeypatch.setattr("relay.audio.mix.available", lambda: True)
    a = regular(20).analysis
    edge = plan(a, a, 20, 20)
    assert fits(edge, edge)
    assert not fits(replace(edge, rate_b=1.01), edge)
    assert not fits(edge, replace(edge, rate_a=1.01))
    assert not fits(replace(edge, entry=0.01), edge)
