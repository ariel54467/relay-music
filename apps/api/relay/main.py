"""Loopback-only listening studio with one bounded offline worker."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import feedback
from .audio import boundary_model
from .audio.fixtures import CATALOG, DEMO_ORDER
from .audio.mix import ENGINE
from .audio.stretch import available
from .jobs import MIB, FileResult, Job, JobQueue, Library, Settings
from .planning.playlist import PlanRequest
from .planning.sequence import DEFAULT_CUTOFF, MAX_CUTOFF, MAX_ENTRIES

BASE = Path(__file__).resolve().parents[3]
DATA = Path(os.getenv("RELAY_DATA", BASE / ".relay" / "audio")).resolve()
LIMIT = int(os.getenv("RELAY_FILE_MB", "48")) * MIB
DISK_LIMIT = int(os.getenv("RELAY_DISK_MB", "512")) * MIB
MAX_JOBS = int(os.getenv("RELAY_MAX_JOBS", "3"))
CUTOFF = int(os.getenv("RELAY_EXACT_CUTOFF", str(DEFAULT_CUTOFF)))
ORIGINS = {
    f"http://{host}:{port}"
    for host in ("localhost", "127.0.0.1")
    for port in (5173, int(os.getenv("RELAY_PORT", "8000")))
}


@asynccontextmanager
async def lifespan(app):
    if min(MAX_JOBS, LIMIT, DISK_LIMIT) < 1:
        raise ValueError("Relay job, file and disk limits must be positive.")
    app.state.uploads = BoundedSemaphore(MAX_JOBS)
    if not 2 <= CUTOFF <= MAX_CUTOFF:
        raise ValueError(f"Set RELAY_EXACT_CUTOFF between 2 and {MAX_CUTOFF}.")
    app.state.jobs = JobQueue(DATA, MAX_JOBS, DISK_LIMIT, CUTOFF)
    try:
        yield
    finally:
        app.state.jobs.close()


app = FastAPI(title="Relay", version=ENGINE, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if (origin and origin not in ORIGINS) or request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Use the local Relay studio."}, 403)
    path = request.url.path.rstrip("/")
    batch = path == "/api/v1/analysis" or path.startswith("/api/v1/export/")
    uploading = request.method == "POST" and (
        path == "/api/tracks" or batch or path.startswith("/api/v1/render/")
    )
    if uploading:
        length = request.headers.get("content-length")
        maximum = min(MAX_ENTRIES * LIMIT, DISK_LIMIT) + 1024**2 if batch else 2 * LIMIT + 65536
        if not length or not length.isdigit() or len(length) > 20 or int(length) > maximum:
            return JSONResponse(
                {"detail": "Upload within the configured size and disk limits."}, 413
            )
        if not app.state.uploads.acquire(blocking=False):
            return JSONResponse({"detail": "Too many uploads. Try again shortly."}, 429)
    try:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        if uploading:
            app.state.uploads.release()


@app.get("/api/health")
def health():
    loaded = boundary_model.MODEL is not None
    return {
        "decoder": "libsndfile",
        "stretcher": available(),
        "model": loaded,
        "version": ENGINE,
        "section_model": boundary_model.VERSION if loaded else None,
    }


ADMISSION_ERRORS = {
    429: {"description": "The bounded upload or render queue is full."},
    507: {"description": "Free space by deleting old sessions or raise the local disk limit."},
}
NOT_FOUND = {404: {"description": "Session or job no longer exists."}}


@app.post("/api/demo", response_model=Job, responses=ADMISSION_ERRORS)
def demo(settings: Annotated[Settings, Query()]):
    """Generate or reuse the two original tracks rendered with this engine."""
    return app.state.jobs.demo(settings)


@app.get("/api/demo/playlist")
def demo_playlist():
    """Five generated instrumentals with deliberately abrupt tempo changes."""
    return [{"demo": i, "name": CATALOG[i].name, "bpm": CATALOG[i].bpm} for i in DEMO_ORDER]


@app.post(
    "/api/tracks",
    response_model=Job,
    responses={**ADMISSION_ERRORS, 413: {"description": "Empty file or upload too large."}},
)
def tracks(
    settings: Annotated[Settings, Query()],
    files: Annotated[
        list[UploadFile],
        File(description="Two authorized WAV, MP3 or FLAC files in playback order"),
    ],
):
    """Poll /api/jobs/{id} for each file's decoding, analysis, warnings and errors."""
    if len(files) != 2:
        raise HTTPException(422, "Select exactly two tracks.")
    return upload_job(files, settings=settings)


def upload_job(files, *, settings=None, preview=None, export=None):
    results = []
    for upload in files:
        name = Path((upload.filename or "").replace("\\", "/")).name[:110] or "Untitled"
        item = FileResult(name=name)
        if not upload.size or upload.size > LIMIT:
            item.status = "failed"
            item.error = "Empty file." if not upload.size else f"File exceeds {LIMIT / MIB:g} MiB."
        results.append(item)
    if any(item.error for item in results):
        for item in results:
            if not item.error:
                item.status = "skipped"
        return JSONResponse(
            {"detail": "Check the selected files.", "files": [f.model_dump() for f in results]},
            413,
        )
    if preview:
        return app.state.jobs.preview(*preview, files or None)
    if export:
        return app.state.jobs.export_mix(export, files or None)
    return app.state.jobs.submit(
        results, files, settings=settings or Settings(), kind="preview" if settings else "analysis"
    )


@app.post("/api/v1/analysis", response_model=Job, responses=ADMISSION_ERRORS)
def analyze_playlist(files: Annotated[list[UploadFile], File()]):
    """Analyze each selected source once. Reuse source indices for repeated entries."""
    if not 1 <= len(files) <= MAX_ENTRIES:
        raise HTTPException(422, f"Select one to {MAX_ENTRIES} source files.")
    return upload_job(files)


@app.post("/api/v1/analysis/demo", response_model=Job, responses=ADMISSION_ERRORS)
def analyze_demo():
    """Analyze the five generated sources in their original playlist order."""
    return app.state.jobs.analyze_demo()


@app.post("/api/v1/plans", response_model=Job, responses=ADMISSION_ERRORS)
def playlist_plan(request: PlanRequest):
    """Plan an ordered set of distinct occurrences against completed analysis."""
    return app.state.jobs.playlist(request)


@app.post("/api/v1/render/{plan_id}/{index}", response_model=Job, responses=ADMISSION_ERRORS)
def render_planned(
    plan_id: UUID, index: int, files: Annotated[list[UploadFile] | None, File()] = None
):
    """Render a zero-based planned edge. Resubmit its two source files for local imports."""
    return upload_job(files or [], preview=(plan_id, index))


@app.post("/api/v1/export/{plan_id}", response_model=Job, responses=ADMISSION_ERRORS)
def export_mix(plan_id: UUID, files: Annotated[list[UploadFile] | None, File()] = None):
    """Export one adaptive plan. Resubmit imports in their original analysis order."""
    return upload_job(files or [], export=plan_id)


def export_path(job_id: UUID, artifact: Literal["mix.wav", "cues.json"]):
    with app.state.jobs.stream(job_id, artifact) as path:
        yield path


@app.get("/api/v1/exports/{job_id}/{artifact}")
def exported(path: Annotated[Path, Depends(export_path)]):
    """Stream or download the rendered WAV or its sample-indexed JSON cue sheet."""
    return FileResponse(
        path, media_type="audio/wav" if path.suffix == ".wav" else "application/json"
    )


@app.get("/api/jobs/{job_id}", response_model=Job, responses=NOT_FOUND)
def get_job(job_id: UUID):
    """Ready preview jobs include three WAV URLs. The job ID is also the session ID."""
    return app.state.jobs.get(job_id)


@app.delete(
    "/api/jobs/{job_id}",
    response_model=Job,
    responses={**NOT_FOUND, 409: {"description": "Job already finished."}},
)
def cancel_job(job_id: UUID):
    """Cancel queued work immediately. Poll running work until cleanup finishes."""
    return app.state.jobs.cancel(job_id)


@app.get("/api/sessions", response_model=Library)
def sessions():
    """List local sessions, actual audio bytes and additional space reserved for active jobs."""
    return app.state.jobs.library()


@app.delete(
    "/api/sessions/{session_id}",
    status_code=204,
    responses={**NOT_FOUND, 409: {"description": "Session is active or files are in use."}},
)
def delete_session(session_id: UUID):
    """Remove the session files, SQLite record and any dependent playlist plans."""
    app.state.jobs.delete(session_id)


def preview(job_id: UUID, mode: Literal["original", "fixed", "smart"]):
    with app.state.jobs.stream(job_id, mode) as path:
        yield path


@app.get("/api/audio/{job_id}/{mode}")
def audio(path: Annotated[Path, Depends(preview)]):
    """Fetch a rendered stereo WAV. Supports HTTP Range requests."""
    return FileResponse(path, media_type="audio/wav")


@app.post("/api/v1/comparisons/{job_id}")
def comparison(job_id: UUID):
    """Randomize two verified excerpts without identifying the processing choices."""
    return feedback.begin(app.state.jobs, job_id)


def audition(trial: UUID, side: Literal["a", "b"]):
    with feedback.listen(app.state.jobs, trial, side) as path:
        yield path


@app.get("/api/v1/listen/{trial}/{side}")
def blind_audio(path: Annotated[Path, Depends(audition)]):
    return FileResponse(path, media_type="audio/wav")


@app.post("/api/v1/feedback", status_code=204)
def rate(response: feedback.Response):
    """Record one local, randomized within-pair choice or personal judgment."""
    feedback.save(app.state.jobs, response)


@app.delete("/api/v1/feedback", status_code=204)
def clear_feedback():
    """Forget all locally saved choices and expire outstanding listening trials."""
    with app.state.jobs.database() as db:
        db.execute("DELETE FROM trials")


dist = BASE / "apps" / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="studio")
