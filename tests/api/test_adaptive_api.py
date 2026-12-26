"""Full worker, serializer, local playback and trial lifecycle on generated music."""

import io
import time
from uuid import uuid4

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from relay import main
from relay.audio import RATE
from relay.feedback import split_for_tracks


def done(client, response, status="ready"):
    assert response.status_code == 200, response.text
    record = response.json()
    limit = time.monotonic() + 90
    while record["status"] in ("queued", "running"):
        assert time.monotonic() < limit
        time.sleep(0.1)
        record = client.get("/api/jobs/" + record["id"]).json()
    assert record["status"] == status, record["message"]
    return record


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    with TestClient(main.app) as client:
        yield client


def test_trial_audio_mapping_response_and_deletion(studio, monkeypatch):
    job = done(studio, studio.post("/api/demo?adaptive=true"))
    data = job["result"]
    assert data["settings"]["adaptive"] and data["alternatives"] and data["comparison"]
    assert data["quality"]["metrics"]["peak"] < 0.9
    assert data["plan"]["outgoing_id"] == data["tracks"][0]["id"]
    assert all(t["candidate_id"] != data["plan"]["candidate_id"] for t in data["alternatives"])
    assert studio.post("/api/demo?adaptive=true").json()["id"] == job["id"]
    route = "/api/v1/comparisons/" + job["id"]
    monkeypatch.setattr("relay.feedback.secrets.randbelow", lambda _: 0)
    trial = studio.post(route).json()
    assert set(trial) == {"id", "a", "b"}
    a, b = [studio.get(trial[side]) for side in ("a", "b")]
    assert len(a.content) == len(b.content) and a.content != b.content
    assert studio.get(trial["a"], headers={"Range": "bytes=0-43"}).status_code == 206
    assert "content-disposition" not in a.headers
    levels = [
        pyln.Meter(RATE).integrated_loudness(sf.read(io.BytesIO(r.content))[0]) for r in (a, b)
    ]
    assert abs(levels[0] - levels[1]) < 0.1
    monkeypatch.setattr("relay.feedback.secrets.randbelow", lambda _: 1)
    other = studio.post(route).json()
    assert studio.get(other["a"]).content == b.content
    url = "/api/v1/feedback"
    label = {"listener": str(uuid4()), "choice": "a", "id": trial["id"]}
    assert studio.post(url, json={**label, "objective": "next_song"}).status_code == 422
    assert studio.post(url, json=label).status_code == 204
    assert studio.post(url, json=label).status_code == 409
    assert studio.get(trial["a"]).status_code == 404
    assert (
        studio.post(
            url, json={**label, "id": other["id"], "choice": "tie", "objective": "personal"}
        ).status_code
        == 204
    )
    with main.app.state.jobs.database() as db:
        assert db.execute(
            "SELECT first,objective,choice FROM trials ORDER BY rowid"
        ).fetchall() == [(0, "transition", "a"), (1, "personal", "tie")]
    assert studio.delete(url).status_code == 204
    with main.app.state.jobs.database() as db:
        assert not db.execute("SELECT * FROM trials").fetchall()
    assert (
        studio.post(
            url, json={**label, "id": studio.post(route).json()["id"], "choice": "skip"}
        ).status_code
        == 204
    )
    assert studio.delete("/api/sessions/" + job["id"]).status_code == 204
    with main.app.state.jobs.database() as db:
        assert not db.execute("SELECT * FROM trials").fetchall()
        assert not db.execute("SELECT * FROM auditions").fetchall()


def test_playlist_cache_alternative_render_and_round_trip(studio):
    analysis = done(studio, studio.post("/api/v1/analysis/demo"))
    request = {
        "analysis_id": analysis["id"],
        "adaptive": True,
        "entries": [{"source": i, "id": n + 55} for n, i in enumerate([0, 4, 0])],
    }
    route = "/api/v1/plans"
    plan = done(studio, studio.post(route, json=request))
    result = plan["result"]
    assert result["edges"][0]["incoming_id"] == "56"
    assert result["edges"][1]["incoming_id"] == "57"
    preview = done(studio, studio.post("/api/v1/render/" + plan["id"] + "/0"))["result"]
    assert preview["settings"]["adaptive"]
    if not preview["quality"]["attempts"]:
        assert preview["plan"] == result["edges"][0]
    export = done(studio, studio.post("/api/v1/export/" + plan["id"]))["result"]
    sheet = studio.get(export["cues"]).json()
    full, _ = sf.read(io.BytesIO(studio.get(export["wav"]).content))
    short, _ = sf.read(io.BytesIO(studio.get(preview["smart"]["url"]).content))
    edge = sheet["transitions"][0]
    assert edge["candidate_id"] == preview["plan"]["candidate_id"]
    if edge["technique"] == "dj":
        handoff = round(preview["smart"]["bass_handoff"] * RATE)
        assert edge["bass_handoff_frame"] == edge["start_frame"] + handoff
    assert sheet["transitions"][1]["start_frame"] > edge["end_frame"]
    assert sheet["frames"] == len(full)
    pos = round(preview["smart"]["start"] * RATE)
    n = edge["overlap_frames"]
    if n:
        actual = full[edge["start_frame"] : edge["end_frame"]]
        assert np.corrcoef(actual.ravel(), short[pos : pos + n].ravel())[0, 1] > 0.9999
    alternative = next(t for t in preview["alternatives"] if t["technique"] == "cut")
    edit = {"55": {"adaptive": True, "candidate": alternative["candidate_id"]}}
    changed = done(studio, studio.post(route, json={**request, "edits": edit}))
    assert changed["id"] != plan["id"] and changed["result"]["edges"][0] == alternative
    heard = done(studio, studio.post("/api/v1/render/" + changed["id"] + "/0"))["result"]
    assert heard["smart"]["overlap"] == 0 and heard["plan"]["technique"] == "cut"
    optimized = done(studio, studio.post(route, json={**request, "preserve": False}))["result"]
    assert optimized["total"] >= result["total"]


def test_validation_and_trial_objective_partition(studio):
    for query in (
        "bars=3",
        "bars=4",
        "adaptive=true&bars=8&technique=cut",
        "candidate=x",
        "adaptive=true&technique=beat&fade=2",
        "adaptive=true&technique=echo",
    ):
        assert studio.post("/api/demo?" + query).status_code == 422
    assert split_for_tracks(["00000001", "00000002"]) == "train"
    assert split_for_tracks(["00000005", "00000000"]) == "held-out"
    for pair in (["00000001", "00000000"], ["00000000", "00000001"]):
        assert split_for_tracks(pair) == "excluded"


def test_local_mix_uses_verified_sources_and_publishes_matching_json(studio, tmp_path, monkeypatch):
    def source(hz):
        samples = 0.25 * np.cos(2 * np.pi * hz * np.arange(12 * RATE) / RATE)
        buffer = io.BytesIO()
        sf.write(buffer, samples, RATE, format="WAV")
        return ("files", (f"tone-{hz}.wav", buffer.getvalue()))

    files = [source(hz) for hz in (220, 330, 440)]
    analysis = done(studio, studio.post("/api/v1/analysis", files=files))
    request = {
        "analysis_id": analysis["id"],
        "adaptive": True,
        "technique": "native",
        "fade": 2,
        "entries": [{"source": i, "id": 10 + j} for j, i in enumerate([2, 1, 0, 2])],
    }
    plan = done(studio, studio.post("/api/v1/plans", json=request))
    url = "/api/v1/export/" + plan["id"]
    assert studio.post(url).status_code == 422
    wrong = done(studio, studio.post(url, files=files[::-1]), "failed")
    assert "changed" in wrong["message"] and not (tmp_path / wrong["id"]).exists()
    queue = main.app.state.jobs
    with monkeypatch.context() as patch:
        patch.setattr(queue, "disk_limit", 32 * 1024**2)
        assert studio.post(url, files=files).status_code == 507
    job = done(studio, studio.post(url, files=files))
    assert job["kind"] == "export"
    result = job["result"]
    sheet = studio.get(result["cues"]).json()
    assert sheet["plan_id"] == plan["id"] and sheet["names"] == [
        "tone-440",
        "tone-330",
        "tone-220",
        "tone-440",
    ]
    assert sheet["frames"] == result["frames"] == 42 * RATE
    assert [t["start_frame"] for t in sheet["transitions"]] == [10 * RATE, 20 * RATE, 30 * RATE]
    assert [s["id"] for s in sheet["sources"]] == [10, 11, 12, 13]
    assert not list(tmp_path.rglob("input-*"))
    part = studio.get(result["wav"], headers={"Range": "bytes=0-43"})
    assert (
        part.status_code == 206 and int.from_bytes(part.content[40:44], "little") == 42 * RATE * 4
    )
    samples, rate = sf.read(io.BytesIO(studio.get(result["wav"]).content))
    assert rate == RATE and np.max(abs(samples)) < 0.9
    for index, hz in enumerate([440, 330, 220, 440]):
        pos = sheet["sources"][index]["start_frame"] + 4 * RATE
        assert np.argmax(abs(np.fft.rfft(samples[pos : pos + RATE, 0]))) == hz
    assert studio.delete("/api/sessions/" + job["id"]).status_code == 204
    assert studio.get(result["wav"]).status_code == 404
