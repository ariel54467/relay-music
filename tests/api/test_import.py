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


@pytest.mark.parametrize(
    "payload,warning",
    [
        (b"fake", "Cannot decode"),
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
        assert not list(tmp_path.rglob("input-*"))
        part = client.get(data["smart"]["url"], headers={"Range": "bytes=0-43"})
        assert (
            part.status_code == 206 and part.content.startswith(b"RIFF") and len(part.content) == 44
        )
        assert client.get("/api/audio/invalid/smart").status_code == 422
        bad = client.post("/api/tracks", files=[files[0], ("files", ("wrong.wav", b"wrong"))])
        failed = wait(client, bad.json())
        assert failed["status"] == "failed" and "wrong.wav" in failed["message"]
        assert not (tmp_path / failed["id"]).exists()
