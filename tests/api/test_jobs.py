import json
import sqlite3
import time
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from relay import jobs, main


def submit(client):
    return client.post(
        "/api/tracks", files=[("files", ("a.wav", b"a")), ("files", ("b.wav", b"b"))]
    )


def wait_for(client, key, status):
    deadline = time.monotonic() + 5
    while True:
        job = client.get("/api/jobs/" + key).json()
        if job["status"] == status:
            return job
        assert time.monotonic() < deadline, job
        time.sleep(0.01)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    monkeypatch.setattr(main, "MAX_JOBS", 2)
    return tmp_path


def test_cancel_queued_and_running_jobs(workspace, monkeypatch):
    started, resume = Event(), Event()
    decoded = []

    def decode(path):
        decoded.append(path)
        started.set()
        assert resume.wait(5)
        return np.zeros((12, 2)), []

    monkeypatch.setattr("relay.jobs.decode", decode)
    with TestClient(main.app) as client:
        try:
            first = submit(client).json()["id"]
            assert started.wait(5)
            second = submit(client).json()["id"]
            assert submit(client).status_code == 429
            assert client.delete("/api/sessions/" + first).status_code == 409
            cancelled = client.delete("/api/jobs/" + second).json()
            assert cancelled["status"] == "cancelled"
            assert all(item["status"] == "cancelled" for item in cancelled["files"])
            assert not (workspace / second).exists()
            assert client.delete("/api/jobs/" + second).json() == cancelled
            # Cancelling a waiting job frees its slot even while the worker is busy.
            third = submit(client).json()["id"]
            assert client.delete("/api/jobs/" + third).json()["status"] == "cancelled"
            assert client.delete("/api/jobs/" + first).json()["status"] == "cancelling"
        finally:
            resume.set()
        assert wait_for(client, first, "cancelled")["result"] is None
        assert not (workspace / first).exists()
        assert len(decoded) == 1
        assert client.get(f"/api/audio/{first}/smart").status_code == 409
        assert client.delete("/api/sessions/" + first).status_code == 204
        assert client.get("/api/jobs/" + first).status_code == 404


@pytest.mark.parametrize("cancel", [True, False])
def test_partial_render_cleanup(workspace, monkeypatch, cancel):
    started, resume = Event(), Event()
    section = SimpleNamespace(bpm=None)
    monkeypatch.setattr("relay.jobs.decode", lambda path: (np.zeros((12, 2)), []))
    monkeypatch.setattr(
        "relay.jobs.analyze", lambda audio: SimpleNamespace(outro=section, intro=section)
    )

    def render(a, b, aa, bb, directory, **kwargs):
        (directory / "original.wav").write_bytes(b"partial")
        started.set()
        assert resume.wait(5)
        if not cancel:
            raise ValueError("Render failed")
        (directory / "smart.wav").write_bytes(b"late")
        return {"smart": {}, "original": {}}

    monkeypatch.setattr("relay.jobs.render", render)
    with TestClient(main.app) as client:
        try:
            key = submit(client).json()["id"]
            assert started.wait(5)
            assert client.get(f"/api/audio/{key}/original").status_code == 409
            if cancel:
                assert client.delete("/api/jobs/" + key).json()["status"] == "cancelling"
        finally:
            resume.set()
        job = wait_for(client, key, "cancelled" if cancel else "failed")
        assert job["result"] is None
        assert not (workspace / key).exists()
        assert client.delete("/api/sessions/" + key).status_code == 204
        assert not client.get("/api/sessions").json()["sessions"]


def test_disk_reservation_and_recovery(workspace, monkeypatch):
    started, resume = Event(), Event()

    def decode(path):
        started.set()
        assert resume.wait(5)
        raise ValueError("Bad track")

    monkeypatch.setattr("relay.jobs.decode", decode)
    monkeypatch.setattr(main, "DISK_LIMIT", 32 * 1024**2)
    with TestClient(main.app) as client:
        try:
            first = submit(client).json()["id"]
            assert started.wait(5)
            assert submit(client).status_code == 507
            library = client.get("/api/sessions").json()
            assert len(library["sessions"]) == 1
            assert library["used_bytes"] + library["reserved_bytes"] == library["limit_bytes"]
        finally:
            resume.set()
        wait_for(client, first, "failed")
        assert client.get("/api/sessions").json()["used_bytes"] == 0
        second = submit(client).json()["id"]
        wait_for(client, second, "failed")
        assert not list(workspace.rglob("input-*"))


def test_restart_keeps_old_demo_and_cleans_unfinished(workspace, monkeypatch):
    monkeypatch.setattr(main, "DISK_LIMIT", jobs.WORKSPACE)
    with TestClient(main.app), main.app.state.jobs.database() as db:
        for state in ["queued", "running", "cancelling", "ready"]:
            key = uuid4()
            directory = workspace / str(key)
            directory.mkdir()
            (directory / "original.wav").write_bytes(b"RIFF")
            row = {"id": str(key), "status": state, "message": state}
            if state == "ready":
                (directory / "fixed.wav").write_bytes(b"RIFF")
                (directory / "smart.wav").write_bytes(b"RIFF")
                row["result"] = {"tracks": [{"name": "A"}, {"name": "B"}]}
            else:
                (directory / "input-0").write_bytes(b"unfinished")
            db.execute(
                "INSERT INTO jobs VALUES (?,?,?,?)",
                (str(key), main.ENGINE, 1, json.dumps(row)),
            )

    with TestClient(main.app) as client:
        library = client.get("/api/sessions").json()
        assert library["used_bytes"] == 12 and library["reserved_bytes"] == 0
        assert [s["names"] for s in library["sessions"]] == [["A", "B"]]
        assert not list(workspace.rglob("input-*"))
        assert client.post("/api/demo").json()["id"] == str(key)
        assert submit(client).status_code == 507
        with main.app.state.jobs.stream(key, "smart"):
            assert client.delete(f"/api/sessions/{key}").status_code == 409
        assert client.delete(f"/api/sessions/{key}").status_code == 204
        assert not list(workspace.rglob("*.wav"))
        assert submit(client).status_code == 200


def test_copy_failure_rolls_back_and_releases_slot(workspace, monkeypatch):
    def fail_copy(source, output, size):
        output.write(b"partial")
        raise OSError("No space left")

    monkeypatch.setattr(main, "MAX_JOBS", 1)
    with TestClient(main.app) as client:
        with monkeypatch.context() as patch:
            patch.setattr("relay.jobs.shutil.copyfileobj", fail_copy)
            assert submit(client).status_code == 507
        assert not list(workspace.rglob("input-*"))
        assert client.get("/api/sessions").json()["sessions"] == []
        assert submit(client).status_code == 200


@pytest.mark.parametrize("persistent", [False, True])
def test_job_persistence_failure_cleans_output_and_worker_survives(
    workspace, monkeypatch, persistent
):
    def process(queue, task):
        (queue.root / str(task.job.id) / "smart.wav").write_bytes(b"RIFF")
        return {"tracks": []}

    def reject_result(queue, job, demo):
        if job.status == "ready" or (persistent and job.status == "failed"):
            raise sqlite3.OperationalError("database or disk is full")
        store(queue, job, demo)

    store = jobs.JobQueue.store
    monkeypatch.setattr(jobs.JobQueue, "process", process)
    with TestClient(main.app) as client:
        with monkeypatch.context() as patch:
            patch.setattr(jobs.JobQueue, "store", reject_result)
            key = submit(client).json()["id"]
            job = wait_for(client, key, "failed")
            assert "storage" in job["message"] and job["result"] is None
            assert not (workspace / key).exists()
            assert client.get("/api/sessions").json()["sessions"][0]["status"] == "failed"
        wait_for(client, submit(client).json()["id"], "ready")


def test_cancel_demo_allows_a_new_demo(workspace, monkeypatch):
    started, resume = Event(), Event()

    def create(path, second):
        started.set()
        assert resume.wait(5)
        path.write_bytes(b"placeholder")

    monkeypatch.setattr("relay.jobs.create", create)
    with TestClient(main.app) as client:
        try:
            first = client.post("/api/demo").json()["id"]
            assert started.wait(5)
            assert client.post("/api/demo").json()["id"] == first
            assert client.delete("/api/jobs/" + first).json()["status"] == "cancelling"
            second = client.post("/api/demo").json()["id"]
            assert second != first
            assert client.delete("/api/jobs/" + second).json()["status"] == "cancelled"
        finally:
            resume.set()
        wait_for(client, first, "cancelled")
        assert not list(workspace.rglob("input-*"))


def test_unknown_session_and_origin(workspace):
    with TestClient(main.app) as client:
        key = str(uuid4())
        for endpoint in ("jobs", "sessions"):
            url = f"/api/{endpoint}/{key}"
            assert client.delete(url, headers={"Origin": "https://example.org"}).status_code == 403
            assert client.delete(url).status_code == 404
            assert client.delete(f"/api/{endpoint}/invalid").status_code == 422


def test_session_count_limit_includes_failed_imports(workspace, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_SESSIONS", 1)
    with TestClient(main.app) as client:
        first = submit(client).json()["id"]
        wait_for(client, first, "failed")
        assert submit(client).status_code == 507
        assert client.delete("/api/sessions/" + first).status_code == 204
        assert submit(client).status_code == 200


def test_demo_cache_includes_cue_settings(workspace, monkeypatch):
    def process(queue, task):
        for mode in ("smart", "original", "fixed"):
            (workspace / str(task.job.id) / f"{mode}.wav").write_bytes(b"RIFF")
        return {"tracks": []}

    monkeypatch.setattr(jobs.JobQueue, "process", process)
    with TestClient(main.app) as client:
        keys = []
        for query in (
            "",
            "?end=40&entry=1",
            "?tolerance=0",
            "?fade=2.5",
            "?outgoing=3&incoming=4",
            "?outgoing=4&incoming=3",
        ):
            job = client.post("/api/demo" + query).json()
            keys.append(job["id"])
            wait_for(client, job["id"], "ready")
            assert client.post("/api/demo" + query).json()["id"] == job["id"]
        assert len(set(keys)) == 6
        assert [f["name"] for f in job["files"]] == ["Streetlights", "Low Tide"]
        assert client.post("/api/demo").json()["id"] == keys[0]
        for query in (
            "?tolerance=0.06",
            "?fade=0.1",
            "?fade=6.01",
            "?fade=nan",
            "?entry=-0.01",
            "?end=nan",
            "?unknown=1",
            "?outgoing=-1",
            "?incoming=5",
        ):
            assert client.post("/api/demo" + query).status_code == 422


def test_current_engine_is_readable_without_manually_updating_legacy_versions(
    workspace, monkeypatch
):
    monkeypatch.setattr(jobs, "ENGINE", "relay-future-test")
    key = uuid4()
    with TestClient(main.app) as client:
        main.app.state.jobs.store(
            jobs.Job(id=key, status="ready", message="Ready", result={"tracks": []}), False
        )
        response = client.get(f"/api/jobs/{key}")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
