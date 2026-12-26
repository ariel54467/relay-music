import time
from threading import Event
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from relay import jobs, main
from relay.audio import RATE
from relay.audio.analysis import Analysis, Section


def wait(client, response, status="ready"):
    assert response.status_code == 200, response.text
    job = response.json()
    limit = time.monotonic() + 30
    while job["status"] in ("queued", "running"):
        assert time.monotonic() < limit, job
        time.sleep(0.01)
        job = client.get("/api/jobs/" + job["id"]).json()
    assert job["status"] == status, job
    return job


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    seen = []

    def analyze(audio):
        seen.append(1)
        section = Section(None, [], [])
        return Analysis(section, section, 0, 12)

    def decode(path):
        if path.read_bytes() == b"invalid":
            raise ValueError("Cannot decode.")
        return np.full((12 * RATE, 2), 0.1, dtype=np.float32), []

    monkeypatch.setattr(jobs, "decode", decode)
    monkeypatch.setattr(jobs, "analyze", analyze)
    return seen


def files(*values):
    return [("files", ("song.wav", value.encode())) for value in values]


def request(key):
    return {
        "analysis_id": key,
        "entries": [
            {"id": 5, "source": 0},
            {"id": 9, "source": 1},
            {"id": 2, "source": 0},
        ],
    }


def test_local_analysis_cache_repeats_planning_render_and_cleanup(workspace, tmp_path):
    with TestClient(main.app) as client:
        job = wait(client, client.post("/api/v1/analysis", files=files("a", "b", "a")))
        key = job["id"]
        assert job["kind"] == "analysis"
        assert len(workspace) == 2
        assert not list(tmp_path.rglob("input-*"))
        assert not list(tmp_path.rglob("*.wav"))
    with TestClient(main.app) as client:
        data = request(key)
        plan = wait(client, client.post("/api/v1/plans", json=data))
        assert plan["kind"] == "plan"
        assert plan["result"]["order"] == [5, 9, 2]
        assert plan["result"]["sources"] == [0, 1, 0]
        assert len(plan["result"]["edges"]) == 2
        assert client.post("/api/v1/plans", json=data).json()["id"] == plan["id"]
        changed = wait(client, client.post("/api/v1/plans", json={**data, "tolerance": 0}))
        assert changed["id"] != plan["id"]
        route = "/api/v1/render/" + plan["id"]
        assert client.post(route + "/2").status_code == 422
        assert client.post(route + "/0").status_code == 422
        wrong = wait(client, client.post(route + "/1", files=files("a", "b")), "failed")
        assert "does not match" in wrong["message"]
        rendered = wait(client, client.post(route + "/1", files=files("b", "a")))
        assert rendered["result"]["plan"] == plan["result"]["edges"][1]
        assert len(workspace) == 2
        assert client.delete("/api/sessions/" + key).status_code == 204
        assert client.get("/api/jobs/" + plan["id"]).status_code == 404
        assert client.get(rendered["result"]["smart"]["url"]).status_code == 200
        with main.app.state.jobs.database() as db:
            assert not db.execute("SELECT * FROM sections").fetchall()
        wait(client, client.post("/api/v1/analysis", files=files("a")))
        assert len(workspace) == 3


def test_replan_uses_new_preview_and_preserves_last_good_plan_on_conflict(workspace):
    with TestClient(main.app) as client:
        analysis = wait(client, client.post("/api/v1/analysis", files=files("a", "b")))
        data = request(analysis["id"])
        original = wait(client, client.post("/api/v1/plans", json=data))
        data["edits"] = {"5": {"entry": 3, "fade": 5}}
        edited = wait(client, client.post("/api/v1/plans", json=data))
        assert edited["id"] != original["id"]
        render = wait(
            client, client.post("/api/v1/render/" + edited["id"] + "/0", files=files("a", "b"))
        )
        assert render["result"]["settings"]["fade"] == 5
        assert render["result"]["smart"]["overlap"] == 5
        data["edits"]["9"] = {"fade": 6}
        rejected = wait(client, client.post("/api/v1/plans", json=data), "failed")
        assert "overlap on track 2" in rejected["message"]
        assert client.get("/api/jobs/" + edited["id"]).json() == edited
        assert len(workspace) == 2


def test_rejects_stale_invalid_and_failed_sources(workspace, tmp_path, monkeypatch):
    with TestClient(main.app) as client:
        wait(client, client.post("/api/v1/analysis", files=files("a", "invalid")), "failed")
        with main.app.state.jobs.database() as db:
            assert not db.execute("SELECT * FROM sections").fetchall()
        assert not list(tmp_path.rglob("input-*"))
        assert client.post("/api/v1/plans", json=request(str(uuid4()))).status_code == 404
        job = wait(client, client.post("/api/v1/analysis", files=files("a")))
        data = request(job["id"])
        assert client.post("/api/v1/plans", json=data).status_code == 422
        data["entries"][1]["source"] = 0
        data["entries"][1]["id"] = 5
        assert client.post("/api/v1/plans", json=data).status_code == 422
        monkeypatch.setattr(main, "LIMIT", 1)
        assert client.post("/api/v1/analysis", files=files("abc")).status_code == 413
        assert client.post("/api/v1/analysis", files=files("a") * 201).status_code == 422
        monkeypatch.setattr(jobs, "ANALYSIS_VERSION", "new")
        data["entries"][1]["id"] = 9
        assert client.post("/api/v1/plans", json=data).status_code == 409
        wait(client, client.post("/api/v1/analysis", files=files("a")))
        assert len(workspace) == 3


def test_cancel_analysis_does_not_save_partial_sections(workspace, tmp_path, monkeypatch):
    started, resume = Event(), Event()
    original = jobs.analyze

    def block(audio):
        if workspace:
            started.set()
            assert resume.wait(5)
        return original(audio)

    monkeypatch.setattr(jobs, "analyze", block)
    with TestClient(main.app) as client:
        try:
            job = client.post("/api/v1/analysis", files=files("a", "b")).json()
            assert started.wait(5)
            url = "/api/jobs/" + job["id"]
            assert client.delete(url).json()["status"] == "cancelling"
        finally:
            resume.set()
        wait(client, client.get(url), "cancelled")
        with main.app.state.jobs.database() as db:
            assert not db.execute("SELECT * FROM sections").fetchall()
        assert not list(tmp_path.rglob("input-*"))


def test_old_plan_remains_readable_but_cannot_render(workspace):
    with TestClient(main.app) as client:
        analysis = wait(client, client.post("/api/v1/analysis", files=files("a", "b")))
        plan = wait(client, client.post("/api/v1/plans", json=request(analysis["id"])))
        with main.app.state.jobs.database() as db:
            db.execute(
                "UPDATE jobs SET body=json_set(body,'$.result.version',?) WHERE id=?",
                ("relay-0.7.1", plan["id"]),
            )
        assert client.get("/api/jobs/" + plan["id"]).status_code == 200
        for route in ("/api/v1/render/" + plan["id"] + "/0", "/api/v1/export/" + plan["id"]):
            rejected = client.post(route)
            assert rejected.status_code == 409
            assert "Replan" in rejected.json()["detail"]
