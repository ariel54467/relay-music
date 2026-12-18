"""One local audio worker. Serialize admission, progress, cancellation and cleanup."""

import logging
import shutil
import sqlite3
from concurrent.futures import CancelledError
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from hashlib import file_digest
from pathlib import Path
from threading import Condition, Event, Thread
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from .audio import RATE
from .audio.analysis import analyze
from .audio.decode import decode
from .audio.fixtures import CATALOG, create
from .audio.mix import ENGINE, render

MIB = 1024**2
# Inputs are unlinked before rendering. Allow either demo source or both preview WAVs.
WORKSPACE = 32 * MIB
MAX_SESSIONS = 256
Status = Literal["queued", "running", "cancelling", "cancelled", "ready", "failed"]
log = logging.getLogger(__name__)


class Track(BaseModel):
    id: UUID
    name: str
    sha256: str
    duration: float
    rate: int = RATE
    bpm: float | None
    warnings: list[str]


class FileResult(BaseModel):
    name: str
    status: Literal[
        "queued", "decoding", "analyzing", "ready", "failed", "cancelled", "skipped"
    ] = "queued"
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    outgoing: int = Field(default=0, ge=0, lt=len(CATALOG))
    incoming: int = Field(default=1, ge=0, lt=len(CATALOG))

    tolerance: float = Field(
        default=0.03, ge=0, le=0.05, description="Maximum fractional tempo change per source"
    )
    end: float | None = Field(default=None, gt=0, description="Last outgoing source second to keep")
    entry: float | None = Field(
        default=None, ge=0, le=30, description="First incoming source second to keep"
    )


class Job(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "a8c7c1e0-b6d4-40e8-accb-fe0530e6d744",
                    "status": "running",
                    "message": "Analyzing rhythm · 2 of 2",
                    "files": [
                        {"name": "lead.mp3", "status": "ready", "warnings": [], "error": None},
                        {"name": "next.flac", "status": "analyzing", "warnings": [], "error": None},
                    ],
                    "result": None,
                }
            ]
        }
    )

    id: UUID
    status: Status
    message: str
    files: list[FileResult] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    result: dict | None = None


class Session(BaseModel):
    id: UUID
    status: Status
    names: list[str]
    demo: bool
    size_bytes: int


class Library(BaseModel):
    sessions: list[Session]
    used_bytes: int
    reserved_bytes: int
    limit_bytes: int


@dataclass
class Task:
    job: Job
    demo: bool
    reservation: int
    stop: Event = field(default_factory=Event)

    def checkpoint(self):
        if self.stop.is_set():
            raise CancelledError


def size(directory: Path):
    total = 0
    for path in directory.glob("*"):
        try:
            total += path.stat().st_size
        except FileNotFoundError:
            pass  # The worker just finished reading this input.
    return total


def remove(directory: Path):
    if directory.exists():
        shutil.rmtree(directory)


class JobQueue:
    def __init__(self, root: Path, max_jobs: int, disk_limit: int):
        self.root = root
        self.max_jobs = max_jobs
        self.disk_limit = disk_limit
        self.active: dict[UUID, Task] = {}
        self.readers: dict[UUID, int] = {}
        self.condition = Condition()
        self.closing = False
        self.worker = Thread(target=self.run, name="relay")
        root.mkdir(exist_ok=True, parents=True)
        with self.database() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs "
                "(id TEXT PRIMARY KEY, version TEXT, demo INTEGER, body TEXT)"
            )
            unfinished = db.execute(
                "SELECT id FROM jobs WHERE json_extract(body, '$.status') "
                "IN ('queued','running','cancelling')"
            ).fetchall()
            for (key,) in unfinished:
                remove(root / str(UUID(key)))
                db.execute("DELETE FROM jobs WHERE id=?", (key,))
        self.worker.start()

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.root / "relay.db")) as db, db:
            yield db

    def close(self):
        with self.condition:
            self.closing = True
            for task in self.active.values():
                task.stop.set()
            self.condition.notify()
        self.worker.join()

    def store(self, job: Job, demo: bool):
        with self.database() as db:
            db.execute(
                "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?)",
                (str(job.id), ENGINE, demo, job.model_dump_json()),
            )

    def get(self, key: UUID):
        with self.condition, self.database() as db:
            row = db.execute(
                "SELECT body FROM jobs WHERE id=? AND version=?", (str(key), ENGINE)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Preview expired. Load the pair again.")
            return self.read_job(row[0])

    def read_job(self, body: str):
        job = Job.model_validate_json(body)
        # A full disk may even reject the final failure record. Never poll it forever.
        if job.status in {"queued", "running", "cancelling"} and job.id not in self.active:
            job.status = "failed"
            job.message = "Job interrupted. Check local storage and retry."
        return job

    def library(self):
        with self.condition, self.database() as db:
            rows = db.execute("SELECT body, demo FROM jobs ORDER BY rowid DESC")
            sessions = []
            used = reserved = 0
            for body, demo in rows:
                job = self.read_job(body)
                names = [f.name for f in job.files]
                if not names and job.result:  # Older sessions did not keep file statuses.
                    names = [track["name"] for track in job.result.get("tracks", [])]
                n = size(self.root / str(job.id))
                sessions.append(
                    Session(id=job.id, status=job.status, names=names, demo=demo, size_bytes=n)
                )
                used += n
                if job.id in self.active:
                    reserved += max(0, self.active[job.id].reservation - n)
            return Library(
                sessions=sessions,
                used_bytes=used,
                reserved_bytes=reserved,
                limit_bytes=self.disk_limit,
            )

    def demo(self, settings: Settings):
        with self.condition, self.database() as db:
            row = db.execute(
                "SELECT body FROM jobs WHERE demo=1 AND version=? "
                "AND coalesce(json_extract(body, '$.settings.tolerance'), 0.03)=? "
                "AND json_extract(body, '$.settings.end') IS ? "
                "AND json_extract(body, '$.settings.entry') IS ? "
                "AND coalesce(json_extract(body, '$.settings.outgoing'), 0)=? "
                "AND coalesce(json_extract(body, '$.settings.incoming'), 1)=? "
                "AND json_extract(body, '$.status') IN ('ready','queued','running') "
                "ORDER BY rowid DESC LIMIT 1",
                (
                    ENGINE,
                    settings.tolerance,
                    settings.end,
                    settings.entry,
                    settings.outgoing,
                    settings.incoming,
                ),
            ).fetchone()
            if row:
                job = self.read_job(row[0])
                if job.status in {"queued", "running"} or (
                    job.status == "ready"
                    and all(
                        (self.root / str(job.id) / f"{mode}.wav").is_file()
                        for mode in ("original", "smart")
                    )
                ):
                    return job
            return self.submit(
                [FileResult(name=CATALOG[i].name) for i in (settings.outgoing, settings.incoming)],
                settings=settings,
            )

    def submit(
        self,
        files: list[FileResult],
        uploads: list[UploadFile] | None = None,
        *,
        settings: Settings,
    ):
        with self.condition:
            if self.closing or len(self.active) >= self.max_jobs:
                raise HTTPException(429, "Render queue full. Try again shortly.")
            library = self.library()
            if len(library.sessions) >= MAX_SESSIONS:
                raise HTTPException(507, "Session limit reached. Delete an old session and retry.")
            reservation = max(WORKSPACE, sum(f.size for f in uploads or []))
            if reservation + library.used_bytes + library.reserved_bytes > self.disk_limit:
                raise HTTPException(
                    507,
                    f"Relay needs {reservation / MIB:.1f} MiB free. Delete a session or raise RELAY_DISK_MB.",
                )
            job = Job(
                id=uuid4(),
                status="queued",
                message="Waiting for audio worker",
                files=files,
                settings=settings,
            )
            task = Task(job, uploads is None, reservation)
            directory = self.root / str(job.id)
            try:
                self.store(job, task.demo)  # Recovery can find even an interrupted input copy.
                directory.mkdir()
                for i, upload in enumerate(uploads or []):
                    with (directory / f"input-{i}").open("wb") as output:
                        shutil.copyfileobj(upload.file, output, MIB)
            except (OSError, sqlite3.Error) as exc:
                remove(directory)
                with self.database() as db:
                    db.execute("DELETE FROM jobs WHERE id=?", (str(job.id),))
                raise HTTPException(507, "Cannot store inputs. Check free disk space.") from exc
            self.active[job.id] = task
            self.condition.notify()
            return job.model_copy(deep=True)

    def cancel(self, key: UUID):
        with self.condition:
            job = self.get(key)
            if job.status in {"cancelled", "cancelling"}:
                return job
            if key not in self.active:
                raise HTTPException(409, "Job already finished. Delete the session to remove it.")
            task = self.active[key]
            task.stop.set()
            if job.status == "queued":
                self.finish(task)
            else:
                job.status = "cancelling"
                job.message = "Cancelling after the current audio step"
                self.store(job, task.demo)
            return self.get(key)

    def delete(self, key: UUID):
        with self.condition, self.database() as db:
            if key in self.active:
                raise HTTPException(409, "Cancel the job and wait for cleanup before deleting.")
            if key in self.readers:
                raise HTTPException(409, "Preview is still streaming. Stop playback and retry.")
            if not db.execute("SELECT 1 FROM jobs WHERE id=?", (str(key),)).fetchone():
                raise HTTPException(404, "Session not found.")
            try:
                remove(self.root / str(key))
            except OSError as exc:
                raise HTTPException(409, "Session files are in use. Close them and retry.") from exc
            db.execute("DELETE FROM jobs WHERE id=?", (str(key),))

    @contextmanager
    def stream(self, key: UUID, mode: str):
        with self.condition:
            if self.get(key).status != "ready":
                raise HTTPException(409, "Preview is not ready.")
            path = self.root / str(key) / f"{mode}.wav"
            if not path.is_file():
                raise HTTPException(404, "Preview expired. Load the pair again.")
            self.readers[key] = self.readers.get(key, 0) + 1
        try:
            yield path
        finally:
            with self.condition:
                self.readers[key] -= 1
                if not self.readers[key]:
                    del self.readers[key]

    def run(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.active or self.closing)
                if not self.active:
                    return
                task = next(iter(self.active.values()))
                job = task.job
                job.status = "running"
                job.message = "Synthesizing two tracks" if task.demo else "Decoding both files"
                # Publish the claim before a cancel can mistake this task for queued work.
                try:
                    self.store(job, task.demo)
                except sqlite3.Error:
                    log.exception("Unable to start job %s", job.id)
                    job.message = "Could not start job. Check local storage and retry."
                    self.finish(task)
                    continue
            try:
                job.result = self.process(task)
            except CancelledError:
                pass
            except ValueError as exc:
                job.message = str(exc)
            except Exception:
                log.exception("Relay render failed")
                job.message = "Render failed. Check the server log and retry."
            finally:
                with self.condition:
                    self.finish(task)

    def finish(self, task: Task):
        # Commit only after the last possible cancellation and filesystem cleanup.
        job = task.job
        if task.stop.is_set():
            job.status, job.message, job.result = "cancelled", "Cancelled", None
            for item in job.files:
                if item.status not in {"ready", "failed"}:
                    item.status = "cancelled"
        elif job.result is None:
            job.status = "failed"
            for item in job.files:
                if item.status in {"queued", "decoding", "analyzing"}:
                    item.status = "skipped"
        else:
            job.status, job.message = "ready", "Ready"
        del self.active[job.id]
        if job.status == "ready":
            try:
                self.store(job, task.demo)
                return
            except sqlite3.Error:
                log.exception("Cannot save session %s", job.id)
                job.status, job.result = "failed", None
                job.message = "Could not save previews. Check local storage and retry."
        try:
            remove(self.root / str(job.id))
        except OSError:
            log.exception("Cannot clean up session %s", job.id)
            job.status, job.message = "failed", "Cleanup incomplete. Delete this session to retry."
        try:
            self.store(job, task.demo)
        except sqlite3.Error:
            log.exception("Could not save job state. Startup recovery will remove %s", job.id)

    def progress(self, task: Task, message: str):
        with self.condition:
            task.checkpoint()
            task.job.message = message
            self.store(task.job, task.demo)

    def process(self, task: Task):
        job = task.job
        directory = self.root / str(job.id)
        tracks, signals, analyses = [], [], []
        for i, item in enumerate(job.files):
            task.checkpoint()
            source = directory / f"input-{i}"
            if task.demo:
                source = source.with_suffix(".wav")
                create(source, job.settings.incoming if i else job.settings.outgoing)
            item.status = "decoding"
            self.progress(task, f"Decoding file · {i + 1} of 2")
            try:
                audio, item.warnings = decode(source)
                task.checkpoint()
                with source.open("rb") as handle:
                    digest = file_digest(handle, "sha256").hexdigest()
                item.status = "analyzing"
                self.progress(task, f"Analyzing rhythm · {i + 1} of 2")
                analysis = analyze(audio)
            except ValueError as exc:
                item.status, item.error = "failed", str(exc)
                continue
            finally:
                source.unlink(missing_ok=True)
            item.status = "ready"
            signals.append(audio)
            analyses.append(analysis)
            region = analysis.outro if i == 0 else analysis.intro
            tracks.append(
                Track(
                    id=uuid4(),
                    name=item.name if task.demo else Path(item.name).stem,
                    duration=len(audio) / RATE,
                    sha256=digest,
                    bpm=region.bpm,
                    warnings=item.warnings,
                ).model_dump(mode="json")
            )
        errors = [f"{item.name} · {item.error}" for item in job.files if item.error]
        if errors:
            raise ValueError(" ".join(errors))
        self.progress(task, "Rendering both previews")
        result = render(
            *signals,
            *analyses,
            directory,
            checkpoint=task.checkpoint,
            max_bytes=WORKSPACE,
            **job.settings.model_dump(include={"tolerance", "end", "entry"}),
        )
        for mode in ("smart", "original"):
            result[mode]["url"] = f"/api/audio/{job.id}/{mode}"
        return {**result, "tracks": tracks, "demo": task.demo}
