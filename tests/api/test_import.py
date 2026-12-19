import io
import time

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from relay import main
from relay.audio import RATE
from relay.audio.decode import decode


def wait(client, job):
    deadline = time.monotonic() + 90
    while job["status"] in {"queued", "running"}:
        assert time.monotonic() < deadline
        time.sleep(0.1)
        job = client.get("/api/jobs/" + job["id"]).json()
    return job


def song(fmt, seconds=15, silent=False):
    t = np.arange(24000 * seconds) / 24000
    y = np.zeros_like(t) if silent else 0.25 * np.sin(440 * 2 * np.pi * t) * np.exp(-5 * (t % 0.5))
    buffer = io.BytesIO()
    sf.write(buffer, y, 24000, format=fmt)
    return buffer.getvalue()


@pytest.mark.parametrize("fmt", ["MP3", "FLAC", "WAV"])
def test_formats(fmt, tmp_path):
    p = tmp_path / "opaque"
    p.write_bytes(song(fmt))
    y, _ = decode(p)
    assert abs(len(y) / RATE - 15) < 0.05
    assert np.allclose(y[:, 0], y[:, 1])


@pytest.mark.parametrize("rate", [8000, 11025, 37800, 96000, 192000])
def test_resampling_preserves_stereo_timing(rate, tmp_path):
    source = np.zeros((12 * rate, 2), dtype=np.float32)
    source[rate, 0] = 0.5
    source[rate * 11, 1] = 0.5
    path = tmp_path / "odd.wav"
    sf.write(path, source, rate)
    audio, warnings = decode(path)
    assert not warnings and audio.shape == (12 * RATE, 2)
    assert np.all(np.abs(np.argmax(abs(audio), axis=0) - [RATE, 11 * RATE]) <= 1)


@pytest.mark.parametrize("rate,level", [(RATE, 1.3), (96000, 1.0)])
def test_clipping_warning_before_and_after_resampling(rate, level, tmp_path):
    path = tmp_path / "clipped.wav"
    y = np.zeros(12 * rate, dtype=np.float32)
    y[rate] = level
    sf.write(path, y, rate, subtype="FLOAT")
    audio, warnings = decode(path)
    assert "clipping" in warnings[0]
    assert np.max(np.abs(audio)) <= 1


@pytest.mark.parametrize(
    "rate,channels,sample,warning",
    [
        (RATE, 2, np.nan, "Invalid audio"),
        (RATE, 1, np.inf, "Invalid audio"),
        (RATE, 1, 0.0001, "silent"),
        (4000, 1, 0.2, "8–192"),
        (RATE, 3, 0.2, "mono or stereo"),
    ],
)
def test_unsupported_samples(tmp_path, rate, channels, sample, warning):
    path = tmp_path / "invalid.wav"
    sf.write(path, np.full((12 * rate, channels), sample), rate, subtype="FLOAT")
    with pytest.raises(ValueError, match=warning):
        decode(path)


def test_too_long(tmp_path, monkeypatch):
    monkeypatch.setattr("relay.audio.decode.MAX_SECONDS", 14)
    path = tmp_path / "too-long.wav"
    path.write_bytes(song("WAV"))
    with pytest.raises(ValueError, match="no longer than 14"):
        decode(path)


@pytest.mark.parametrize(
    "payload,warning",
    [
        (b"fake", "Cannot decode"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "Cannot decode"),
        (song("WAV", 2), "between"),
        (song("FLAC", silent=True), "silent"),
    ],
)
def test_bad_audio(tmp_path, payload, warning):
    p = tmp_path / "input.wav"
    p.write_bytes(payload)
    with pytest.raises(ValueError, match=warning):
        decode(p)


def test_local_pair_and_ranges(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    with TestClient(main.app) as client:
        assert (
            client.post("/api/demo", headers={"Origin": "https://example.org"}).status_code == 403
        )
        files = [
            ("files", ("../../lead.mp3", song("MP3"))),
            ("files", ("second.flac", song("FLAC"))),
        ]
        assert client.post("/api/tracks", files=files[:1]).status_code == 422
        response = client.post("/api/tracks", files=files)
        assert response.status_code == 200
        result = wait(client, response.json())
        assert result["status"] == "ready", result["message"]
        data = result["result"]
        assert data["tracks"][0]["name"] == "lead"
        assert all(
            s["key"] is None and s["key_confidence"] == 0 for s in data["cues"]["confidence"]
        )
        score = data["plan"]["score"]
        assert score["components"]["harmony"] is None
        assert 0 < score["heuristic_out_of_100"] <= 75
        assert [item["status"] for item in result["files"]] == ["ready", "ready"]
        assert not list(tmp_path.rglob("input-*"))
        part = client.get(data["smart"]["url"], headers={"Range": "bytes=0-43"})
        assert (
            part.status_code == 206 and part.content.startswith(b"RIFF") and len(part.content) == 44
        )
        assert client.get("/api/audio/invalid/smart").status_code == 422
        fixed = client.get(data["fixed"]["url"], headers={"Range": "bytes=0-43"})
        assert fixed.status_code == 206 and fixed.content.startswith(b"RIFF")
        assert data["fixed"]["overlap"] == 4
        key = result["id"]
        sessions = client.get("/api/sessions").json()
        assert sessions["sessions"][0]["names"] == ["lead.mp3", "second.flac"]
        assert sessions["used_bytes"] == sum(p.stat().st_size for p in tmp_path.rglob("*.wav"))
        assert client.delete("/api/jobs/" + key).status_code == 409
        assert client.delete("/api/sessions/" + key).status_code == 204
        assert client.get("/api/jobs/" + key).status_code == 404
        assert client.get(data["smart"]["url"]).status_code == 404
        assert not (tmp_path / key).exists()
        bad = client.post("/api/tracks", files=[files[0], ("files", ("wrong.wav", b"wrong"))])
        failed = wait(client, bad.json())
        assert failed["status"] == "failed" and "wrong.wav" in failed["message"]
        assert [item["status"] for item in failed["files"]] == ["ready", "failed"]
        assert not (tmp_path / failed["id"]).exists()


def test_individual_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    with TestClient(main.app) as client:
        files = [
            ("files", ("../../bad.mp3", b"broken")),
            ("files", ("quiet.wav", song("WAV", silent=True))),
        ]
        job = wait(client, client.post("/api/tracks", files=files).json())
        assert job["status"] == "failed" and job["result"] is None
        a, b = job["files"]
        assert a["name"] == "bad.mp3" and "Cannot decode" in a["error"]
        assert b["name"] == "quiet.wav" and "silent" in b["error"]
        assert not (tmp_path / job["id"]).exists()
        monkeypatch.setattr(main, "LIMIT", 4)
        invalid = client.post(
            "/api/tracks", files=[("files", ("empty.wav", b"")), ("files", ("long.wav", b"12345"))]
        )
        assert invalid.status_code == 413
        assert [f["status"] for f in invalid.json()["files"]] == ["failed", "failed"]
        mixed = client.post(
            "/api/tracks", files=[("files", ("empty.wav", b"")), ("files", ("other.wav", b"1"))]
        )
        assert mixed.status_code == 413
        assert [f["status"] for f in mixed.json()["files"]] == ["failed", "skipped"]
        assert not list(tmp_path.rglob("input-*"))
