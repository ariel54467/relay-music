"""Loopback-only listening demo with one bounded offline worker."""

import logging
import os
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .audio import RATE
from .audio.analysis import analyze
from .audio.decode import decode
from .audio.fixtures import create
from .audio.mix import ENGINE, render
from .audio.stretch import available

BASE = Path(__file__).resolve().parents[3]
DATA = Path(os.getenv("RELAY_DATA", BASE / ".relay" / "audio")).resolve()
LIMIT = int(os.getenv("RELAY_FILE_MB", "48")) * 1024**2
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relay")
SLOTS = BoundedSemaphore(3)
DEMO = Lock()
ORIGINS = {f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8000)}


class Track(BaseModel):
    id: UUID
    name: str
    sha256: str
    duration: float
    rate: int = RATE
    bpm: float | None
    warnings: list[str]


class Job(BaseModel):
    id: UUID
    status: Literal["queued", "running", "ready", "failed"]
    message: str
    result: dict | None = None


def store(job: Job, demo=False):
    with closing(sqlite3.connect(DATA / "relay.db")) as db:
        db.execute(
            "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?)",
            (str(job.id), ENGINE, demo, job.model_dump_json()),
        )
        db.commit()


@asynccontextmanager
async def lifespan(_app):
    DATA.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DATA / "relay.db")) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, version TEXT, demo INTEGER, body TEXT)"
        )
        # A stopped process cannot finish work it had left in the in-memory queue.
        unfinished = db.execute(
            "SELECT id FROM jobs WHERE json_extract(body, '$.status') IN ('queued','running')"
        ).fetchall()
        for (key,) in unfinished:
            shutil.rmtree(DATA / str(UUID(key)), ignore_errors=True)
            db.execute("DELETE FROM jobs WHERE id=?", (key,))
        db.commit()
    yield


app = FastAPI(title="Relay", version=ENGINE, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if (origin and origin not in ORIGINS) or request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Use the local Relay studio."}, 403)
    if request.method == "POST":
        length = request.headers.get("content-length")
        if not length or not length.isdigit() or int(length) > 2 * LIMIT + 65536:
            return JSONResponse(
                {"detail": "Upload two files within the configured size limit."}, 413
            )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def work(job: Job, names: list[str], demo: bool):
    directory = DATA / str(job.id)
    try:
        job.status = "running"
        job.message = "Synthesizing two tracks" if demo else "Decoding both files"
        store(job, demo)
        tracks, signals, analyses = [], [], []
        for i, name in enumerate(names):
            source = directory / f"input-{i}"
            if demo:
                create(source.with_suffix(".wav"), bool(i))
                source = source.with_suffix(".wav")
            job.message = f"Analyzing rhythm · {i + 1} of 2"
            store(job, demo)
            try:
                audio, warnings = decode(source)
                analysis = analyze(audio)
            except ValueError as exc:
                raise ValueError(f"{name} · {exc}") from exc
            signals.append(audio)
            analyses.append(analysis)
            region = analysis.outro if i == 0 else analysis.intro
            tracks.append(
                Track(
                    id=uuid4(),
                    name=name if demo else Path(name).stem,
                    duration=len(audio) / RATE,
                    sha256=sha256(source.read_bytes()).hexdigest(),
                    bpm=region.bpm,
                    warnings=warnings,
                ).model_dump(mode="json")
            )
        job.message = "Rendering both previews"
        store(job, demo)
        result = render(*signals, *analyses, directory)
        for mode in ("smart", "original"):
            result[mode]["url"] = f"/api/audio/{job.id}/{mode}"
        job.result = {**result, "tracks": tracks, "demo": demo}
        job.status = "ready"
        job.message = "Ready"
    except Exception as exc:
        job.status = "failed"
        job.message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "Render failed. Check the server log and retry."
        )
        if not isinstance(exc, ValueError):
            logging.getLogger(__name__).exception("Relay render failed")
        shutil.rmtree(directory, ignore_errors=True)
    finally:
        for source in directory.glob("input-*"):
            source.unlink(missing_ok=True)
        SLOTS.release()
    store(job, demo)


def submit(files: list[UploadFile] | None = None):
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Render queue full. Try again shortly.")
    job = Job(id=uuid4(), status="queued", message="Waiting for audio worker")
    directory = DATA / str(job.id)
    try:
        directory.mkdir()
        names = ["Afterglow", "Nightfall"]
        if files:
            names = []
            for i, upload in enumerate(files):
                name = Path(upload.filename or "Untitled").name[:110]
                if not upload.size or upload.size > LIMIT:
                    raise HTTPException(413, f"{name} · Empty file or over {LIMIT // 1024**2} MB.")
                names.append(name)
                with (directory / f"input-{i}").open("wb") as f:
                    shutil.copyfileobj(upload.file, f, 1024**2)
        store(job, not files)
        POOL.submit(work, job.model_copy(), names, not files)
        return job
    except Exception:
        SLOTS.release()
        shutil.rmtree(directory, ignore_errors=True)
        raise


@app.get("/api/health")
def health():
    return {"decoder": "libsndfile", "stretcher": available(), "model": False, "version": ENGINE}


@app.post("/api/demo", response_model=Job)
def demo():
    """Generate or reuse the two original tracks rendered with this engine."""
    with DEMO, closing(sqlite3.connect(DATA / "relay.db")) as db:
        row = db.execute(
            "SELECT body FROM jobs WHERE demo=1 AND version=? ORDER BY rowid DESC LIMIT 1",
            (ENGINE,),
        ).fetchone()
        if row:
            previous = Job.model_validate_json(row[0])
            if previous.status in {"queued", "running"} or (
                previous.status == "ready"
                and all(
                    (DATA / str(previous.id) / f"{mode}.wav").exists()
                    for mode in ("original", "smart")
                )
            ):
                return previous
        return submit()


@app.post("/api/tracks", response_model=Job)
def tracks(
    files: Annotated[
        list[UploadFile],
        File(description="Two authorized WAV, MP3 or FLAC files in playback order"),
    ],
):
    """Decode and render a pair. Poll /api/jobs/{id} until ready or failed."""
    if len(files) != 2:
        raise HTTPException(422, "Select exactly two tracks.")
    return submit(files)


@app.get("/api/jobs/{job_id}", response_model=Job)
def get_job(job_id: UUID):
    with closing(sqlite3.connect(DATA / "relay.db")) as db:
        row = db.execute(
            "SELECT body FROM jobs WHERE id=? AND version=?", (str(job_id), ENGINE)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Preview expired. Load the pair again.")
    return Job.model_validate_json(row[0])


@app.get("/api/audio/{job_id}/{mode}")
def audio(job_id: UUID, mode: Literal["original", "smart"]):
    """Fetch a rendered stereo WAV. Supports HTTP Range requests."""
    if get_job(job_id).status != "ready":
        raise HTTPException(409, "Preview is not ready.")
    path = DATA / str(job_id) / f"{mode}.wav"
    if not path.is_file():
        raise HTTPException(404, "Preview expired. Load the pair again.")
    return FileResponse(path, media_type="audio/wav")


dist = BASE / "apps" / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="studio")
