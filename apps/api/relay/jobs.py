"""One local audio worker. Serialize admission, progress, cancellation and cleanup."""

import logging
import shutil
import sqlite3
from concurrent.futures import CancelledError
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from hashlib import file_digest
from pathlib import Path
from threading import Condition, Event, Thread
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, TypeAdapter

from . import feedback
from .audio import RATE
from .audio.analysis import ANALYSIS_VERSION, Analysis, analyze
from .audio.decode import decode
from .audio.fixtures import CATALOG, DEMO_ORDER, create
from .audio.mix import ENGINE, PREVIEWS, Transition, render
from .audio.stretch import available
from .export import SHEET_LIMIT, Export
from .planning.adaptive import ranked
from .planning.neighbors import safe_retries
from .planning.playlist import PlanRequest, Source, build_plan
from .planning.sequence import DEFAULT_CUTOFF
from .planning.settings import CueSettings

SECTIONS = TypeAdapter(Analysis)
TRANSITION = TypeAdapter(Transition)
Kind = Literal["preview", "analysis", "plan", "export"]

MIB = 1024**2
# Inputs are unlinked before rendering. Allow one demo source or all preview WAVs.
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


class Settings(CueSettings):
    outgoing: int = Field(default=0, ge=0, lt=len(CATALOG))
    incoming: int = Field(default=1, ge=0, lt=len(CATALOG))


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
    kind: Kind = "preview"
    request: PlanRequest | None = None
    cache_key: str | None = None
    _sections: dict[str, Analysis] = PrivateAttr(default_factory=dict)
    _audition: str | None = PrivateAttr(default=None)
    files: list[FileResult] = Field(default_factory=list)
    settings: Settings = Field(default_factory=Settings)
    result: dict | None = None


class Session(BaseModel):
    id: UUID
    status: Status
    names: list[str]
    kind: Kind = "preview"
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
    expected: tuple[str, str] | None = None
    planned: Transition | None = None
    neighbors: tuple[Transition | None, Transition | None] = (None, None)
    export: Export | None = None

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
    def __init__(self, root: Path, max_jobs: int, disk_limit: int, cutoff=DEFAULT_CUTOFF):
        self.cutoff = cutoff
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
            db.execute(
                "CREATE TABLE IF NOT EXISTS sections (owner TEXT REFERENCES jobs(id) "
                "ON DELETE CASCADE, digest TEXT, version TEXT, body BLOB, "
                "PRIMARY KEY (owner,digest,version))"
            )
            db.execute("CREATE INDEX IF NOT EXISTS by_digest ON sections(digest,version)")
            feedback.initialize(db)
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
            db.execute("PRAGMA foreign_keys=ON")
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
                "INSERT INTO jobs VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                (str(job.id), ENGINE, demo, job.model_dump_json()),
            )
            if job.status == "ready" and job._sections:
                db.executemany(
                    "INSERT INTO sections VALUES (?,?,?,?)",
                    [
                        (str(job.id), digest, ANALYSIS_VERSION, SECTIONS.dump_json(analysis))
                        for digest, analysis in job._sections.items()
                    ],
                )
            if job.status == "ready" and job._audition:
                db.execute("INSERT INTO auditions VALUES(?,?)", (str(job.id), job._audition))

    def cached_analysis(self, digest: str):
        with self.database() as db:
            row = db.execute(
                "SELECT body FROM sections WHERE digest=? AND version=? LIMIT 1",
                (digest, ANALYSIS_VERSION),
            ).fetchone()
        return SECTIONS.validate_json(row[0]) if row else None

    def get(self, key: UUID):
        with self.condition, self.database() as db:
            row = db.execute(
                # Saved sessions retain their original audio and plans. Cache
                # lookups below still require the current rendering engine.
                "SELECT body FROM jobs WHERE id=? AND version IN (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(key),
                    ENGINE,
                    "relay-0.11.0",
                    "relay-0.11.0-rules",
                    "relay-0.10.0",
                    "relay-0.10.0-rules",
                    "relay-0.9.1",
                    "relay-0.9.0",
                    "relay-0.8.0",
                    "relay-0.7.2",
                    "relay-0.7.1",
                ),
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
                    Session(
                        id=job.id,
                        kind=job.kind,
                        status=job.status,
                        names=names,
                        demo=demo,
                        size_bytes=n,
                    )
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
                "AND coalesce(json_extract(body, '$.kind'), 'preview')='preview' "
                "AND json_extract(body, '$.cache_key') IS NULL "
                "AND coalesce(json_extract(body, '$.settings.tolerance'), 0.03)=? "
                "AND json_extract(body, '$.settings.fade') IS ? "
                "AND json_extract(body, '$.settings.end') IS ? "
                "AND json_extract(body, '$.settings.entry') IS ? "
                "AND coalesce(json_extract(body, '$.settings.adaptive'),0)=? "
                "AND json_extract(body, '$.settings.bars') IS ? "
                "AND coalesce(json_extract(body, '$.settings.technique'),'auto')=? "
                "AND json_extract(body, '$.settings.candidate') IS ? "
                "AND coalesce(json_extract(body, '$.settings.outgoing'), 0)=? "
                "AND coalesce(json_extract(body, '$.settings.incoming'), 1)=? "
                "AND json_extract(body, '$.status') IN ('ready','queued','running') "
                "ORDER BY rowid DESC LIMIT 1",
                (
                    ENGINE,
                    settings.tolerance,
                    settings.fade,
                    settings.end,
                    settings.entry,
                    settings.adaptive,
                    settings.bars,
                    settings.technique,
                    settings.candidate,
                    settings.outgoing,
                    settings.incoming,
                ),
            ).fetchone()
            if row:
                job = self.read_job(row[0])
                if job.status in {"queued", "running"} or (
                    job.status == "ready"
                    and all(
                        (self.root / str(job.id) / f"{mode}.wav").is_file() for mode in PREVIEWS
                    )
                ):
                    return job
            return self.submit(
                [FileResult(name=CATALOG[i].name) for i in (settings.outgoing, settings.incoming)],
                settings=settings,
            )

    def cached_job(self, key: str):
        with self.database() as db:
            row = db.execute(
                "SELECT body FROM jobs WHERE version=? AND json_extract(body,'$.cache_key')=? "
                "AND json_extract(body,'$.status') IN ('ready','queued','running') "
                "ORDER BY rowid DESC LIMIT 1",
                (ENGINE, key),
            ).fetchone()
        if not row:
            return None
        job = self.read_job(row[0])
        return job if job.status != "failed" else None

    def analyze_demo(self):
        with self.condition:
            key = f"demo-analysis:{ANALYSIS_VERSION}"
            return self.cached_job(key) or self.submit(
                [FileResult(name=CATALOG[i].name) for i in DEMO_ORDER],
                settings=Settings(),
                kind="analysis",
                cache_key=key,
            )

    def ready(self, key: UUID, kind: Kind):
        job = self.get(key)
        if job.kind != kind or job.status != "ready":
            raise HTTPException(409, f"Expected a completed {kind} job.")
        return job

    def playlist(self, request: PlanRequest):
        with self.condition:
            analysis = self.ready(request.analysis_id, "analysis")
            if analysis.result["version"] != ANALYSIS_VERSION:
                raise HTTPException(409, "Playlist analysis expired. Analyze the tracks again.")
            if any(e.source >= len(analysis.files) for e in request.entries):
                raise HTTPException(422, "Choose sources from the analyzed playlist.")
            key = f"plan:{ANALYSIS_VERSION}:{self.cutoff}:{available()}:{request.model_dump_json()}"
            return self.cached_job(key) or self.submit(
                [],
                settings=Settings(**request.defaults()),
                kind="plan",
                request=request,
                cache_key=key,
                demo=analysis.result["demo"],
            )

    def current_plan(self, key: UUID):
        job = self.ready(key, "plan")
        if job.result.get("version") != ENGINE:
            raise HTTPException(409, "Playlist plan expired. Replan with the current engine.")
        return job

    def preview(self, key: UUID, index: int, uploads: list[UploadFile] | None):
        with self.condition:
            job = self.current_plan(key)
            if not 0 <= index < len(job.result["edges"]):
                raise HTTPException(422, "Select an adjacent pair from the planned order.")
            analysis = self.ready(job.request.analysis_id, "analysis")
            if analysis.result["version"] != ANALYSIS_VERSION:
                raise HTTPException(409, "Playlist analysis expired. Analyze the tracks again.")
            demo = analysis.result["demo"]
            if (demo and uploads) or (not demo and len(uploads or []) != 2):
                raise HTTPException(422, "Send the planned pair for local files only.")
            positions = job.result["sources"][index : index + 2]
            edit = job.request.edits.get(job.result["order"][index])
            settings = Settings(**edit.model_dump()) if edit else job.settings
            if demo:
                a, b = (DEMO_ORDER[i] for i in positions)
                settings = settings.model_copy(update={"outgoing": a, "incoming": b})
            expected = tuple(analysis.result["tracks"][i]["sha256"] for i in positions)
            edge = TRANSITION.validate_python(job.result["edges"][index])
            edges = job.result["edges"]
            neighbors = (
                TRANSITION.validate_python(edges[index - 1]) if index else None,
                TRANSITION.validate_python(edges[index + 1]) if index + 1 < len(edges) else None,
            )
            cache_key = f"render:{key}:{index}" if demo else None
            if cache_key:
                cached = self.cached_job(cache_key)
                if cached and (
                    cached.status != "ready"
                    or all(
                        (self.root / str(cached.id) / f"{mode}.wav").is_file() for mode in PREVIEWS
                    )
                ):
                    return cached
            return self.submit(
                [FileResult(name=analysis.files[i].name) for i in positions],
                uploads,
                settings=settings,
                planned=edge,
                neighbors=neighbors,
                expected=expected,
                cache_key=cache_key,
            )

    def export_mix(self, key: UUID, uploads: list[UploadFile] | None):
        with self.condition:
            plan = self.current_plan(key)
            analysis = self.ready(plan.request.analysis_id, "analysis")
            if analysis.result["version"] != ANALYSIS_VERSION:
                raise HTTPException(409, "Playlist analysis expired. Analyze again.")
            demo = analysis.result["demo"]
            if (demo and uploads) or (not demo and len(uploads or []) != len(analysis.files)):
                raise HTTPException(422, "Send all local files in the original analysis order.")
            result = plan.result
            edges = [TRANSITION.validate_python(t) for t in result["edges"]]
            if any(t.technique == "legacy" for t in edges):
                raise HTTPException(422, "Use Adaptive for every transition to render a full mix.")
            export = Export(
                key,
                analysis.id,
                analysis.result["tracks"],
                result["order"],
                result["sources"],
                edges,
                [plan.request.edits.get(i, plan.settings) for i in result["order"][:-1]],
            )
            if export.wav_limit >= 2**32:
                raise HTTPException(413, "Shorten the playlist to fit a standard WAV file.")
            return self.submit(
                [FileResult(name=f.name) for f in analysis.files],
                uploads,
                settings=plan.settings,
                kind="export",
                export=export,
            )

    def submit(
        self,
        files: list[FileResult],
        uploads: list[UploadFile] | None = None,
        *,
        settings: Settings,
        kind: Kind = "preview",
        request: PlanRequest | None = None,
        cache_key: str | None = None,
        demo: bool | None = None,
        expected: tuple[str, str] | None = None,
        planned: Transition | None = None,
        neighbors: tuple[Transition | None, Transition | None] = (None, None),
        export: Export | None = None,
    ):
        with self.condition:
            if self.closing or len(self.active) >= self.max_jobs:
                raise HTTPException(429, "Render queue full. Try again shortly.")
            library = self.library()
            if len(library.sessions) >= MAX_SESSIONS:
                raise HTTPException(507, "Session limit reached. Delete an old session and retry.")
            reservation = (
                0 if kind == "plan" else max(WORKSPACE, sum(f.size for f in uploads or []))
            )
            if export:
                reservation += export.wav_limit + SHEET_LIMIT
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
                kind=kind,
                request=request,
                cache_key=cache_key,
            )
            task = Task(
                job,
                uploads is None if demo is None else demo,
                reservation,
                expected=expected,
                planned=planned,
                neighbors=neighbors,
                export=export,
            )
            directory = self.root / str(job.id)
            try:
                self.store(job, task.demo)  # Recovery can find even an interrupted input copy.
                if kind != "plan":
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
            for task in self.active.values():
                if task.job.request and task.job.request.analysis_id == key:
                    raise HTTPException(409, "Wait for planning to finish before deleting.")
                if task.export and key in (task.export.plan_id, task.export.analysis_id):
                    raise HTTPException(409, "Wait for the mix export to finish before deleting.")
            try:
                remove(self.root / str(key))
            except OSError as exc:
                raise HTTPException(409, "Session files are in use. Close them and retry.") from exc
            db.execute(
                "DELETE FROM jobs WHERE json_extract(body,'$.request.analysis_id')=?", (str(key),)
            )
            db.execute("DELETE FROM jobs WHERE id=?", (str(key),))

    @contextmanager
    def stream(self, key: UUID, mode: str):
        with self.condition:
            job = self.get(key)
            exported = mode in {"mix.wav", "cues.json"}
            if job.status != "ready" or job.kind != ("export" if exported else "preview"):
                raise HTTPException(409, "Preview is not ready.")
            path = self.root / str(key) / (mode if exported else f"{mode}.wav")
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
                job.message = (
                    "Planning playlist"
                    if job.kind == "plan"
                    else ("Synthesizing tracks" if task.demo else "Decoding files")
                )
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
                job._sections.clear()
                return
            except sqlite3.Error:
                log.exception("Cannot save session %s", job.id)
                job.status, job.result = "failed", None
                job.message = "Could not save previews. Check local storage and retry."
        job._sections.clear()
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
        if task.export:
            return task.export.process(
                task, directory, self.cached_analysis, lambda msg: self.progress(task, msg)
            )
        if job.kind == "plan":
            request = job.request
            analysis = self.ready(request.analysis_id, "analysis")
            sources = []
            for track in analysis.result["tracks"]:
                task.checkpoint()
                data = self.cached_analysis(track["sha256"])
                if data is None:
                    raise ValueError("Playlist analysis expired. Analyze the tracks again.")
                sources.append(Source(data, track["duration"]))
            return build_plan(request, sources, self.cutoff, lambda msg: self.progress(task, msg))

        tracks, signals, analyses = [], [], []
        batch = job.kind == "analysis"
        for i, item in enumerate(job.files):
            task.checkpoint()
            source = directory / f"input-{i}"
            if task.demo:
                source = source.with_suffix(".wav")
                create(
                    source,
                    DEMO_ORDER[i]
                    if batch
                    else (job.settings.incoming if i else job.settings.outgoing),
                )
            item.status = "decoding"
            self.progress(task, f"Decoding file · {i + 1} of {len(job.files)}")
            try:
                audio, item.warnings = decode(source)
                task.checkpoint()
                with source.open("rb") as handle:
                    digest = file_digest(handle, "sha256").hexdigest()
                if task.expected and digest != task.expected[i]:
                    raise ValueError(
                        "This file does not match the planned track. Analyze the playlist again."
                    )
                item.status = "analyzing"
                self.progress(task, f"Analyzing rhythm · {i + 1} of {len(job.files)}")
                analysis = (
                    job._sections.get(digest) or self.cached_analysis(digest) or analyze(audio)
                )
                if batch:
                    job._sections[digest] = analysis
            except ValueError as exc:
                item.status, item.error = "failed", str(exc)
                continue
            finally:
                source.unlink(missing_ok=True)
            item.status = "ready"
            if not batch:
                signals.append(audio)
                analyses.append(analysis)
            region = analysis.outro if i == 0 and not batch else analysis.intro
            if job.settings.adaptive:
                region = (analysis.adaptive_outro if i == 0 else analysis.adaptive_intro) or region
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
            del audio
        errors = [f"{item.name} · {item.error}" for item in job.files if item.error]
        if errors:
            raise ValueError(" ".join(errors))
        if batch:
            return {"tracks": tracks, "demo": task.demo, "version": ANALYSIS_VERSION}
        planned = task.planned
        alternatives = ()
        if job.settings.adaptive:
            self.progress(task, "Comparing transition windows")
            options = ranked(
                *analyses,
                *(t["duration"] for t in tracks),
                job.settings,
                outgoing_id=planned.outgoing_id if planned else tracks[0]["id"],
                incoming_id=planned.incoming_id if planned else tracks[1]["id"],
            )
            planned = planned or options[0]
            alternatives = safe_retries(planned, options, *task.neighbors)
        self.progress(task, "Rendering three previews")
        result = render(
            *signals,
            *analyses,
            directory,
            planned=planned,
            alternatives=alternatives,
            checkpoint=task.checkpoint,
            max_bytes=WORKSPACE,
            **job.settings.legacy_controls(),
        )
        if job.settings.adaptive:
            result["settings"] = job.settings.model_dump(exclude={"outgoing", "incoming"})
            actual = result["plan"]["candidate_id"]
            rejected = {p["candidate_id"] for p in result["quality"]["attempts"]}
            others = tuple(
                t
                for t in (planned, *alternatives)
                if t.candidate_id != actual and t.candidate_id not in rejected
            )
            result["alternatives"] = [asdict(t) for t in others]
            self.progress(task, "Checking the comparison audio")
            job._audition = feedback.prepare(
                signals,
                analyses,
                directory,
                result,
                others,
                task.checkpoint,
                WORKSPACE - size(directory),
                [track["sha256"] for track in tracks],
            )
            result["comparison"] = job._audition is not None
        for mode in PREVIEWS:
            result[mode]["url"] = f"/api/audio/{job.id}/{mode}"
        return {**result, "tracks": tracks, "demo": task.demo}
