"""Optional local listening trials. No scores are converted into labels."""

import json
import secrets
import subprocess
from contextlib import contextmanager
from dataclasses import asdict
from typing import Literal
from uuid import UUID, uuid4

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from .audio import RATE, mix

SIDE_FILES = ("listen-0", "listen-1")


class Response(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    listener: UUID
    choice: Literal["a", "b", "tie", "skip"]
    objective: Literal["transition", "personal"] = "transition"


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS auditions (
            owner TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
            features TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS trials (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL REFERENCES auditions(owner) ON DELETE CASCADE,
            first INTEGER NOT NULL,
            listener TEXT,
            objective TEXT,
            choice TEXT
        );
    """)


def _extract(audio, info, frames):
    middle = round((info["start"] + info["overlap"] / 2) * RATE)
    start = min(max(0, middle - frames // 2), len(audio) - frames)
    excerpt = audio[start : start + frames].copy()
    # The excerpt starts and stops inside source audio.
    fade = np.linspace(0, 1, round(0.01 * RATE))[:, None]
    excerpt[: len(fade)] *= fade
    excerpt[-len(fade) :] *= fade[::-1]
    return excerpt


def prepare(signals, analyses, directory, result, alternatives, checkpoint, remaining, digests):
    """Keep two equal-length, level-matched excerpts only if both renders pass."""
    chosen = result["plan"]
    rejected = {t["candidate_id"] for t in result["quality"]["attempts"]}
    # Prefer another processing choice at the same cues and similar duration.
    others = sorted(
        (p for p in alternatives if p.candidate_id not in rejected),
        key=lambda t: (
            abs(t.entry - chosen["entry"]) + abs(t.end - chosen["end"]),
            abs(t.overlap - chosen["overlap"]),
        ),
    )
    if not others:
        return None
    other = others[0]
    checkpoint()
    try:
        variant, metadata = mix.render_variant(*signals, *analyses, other, checkpoint)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        # Comparison is optional. A rejected alternative cannot replace the
        # verified primary preview or produce a training record.
        return None
    checkpoint()
    smart, _ = sf.read(directory / "smart.wav", dtype="float32")
    frames = min(
        len(smart), len(variant), round((max(other.overlap, chosen["overlap"]) + 10) * RATE)
    )
    if frames < RATE or 88 + 8 * frames > remaining:
        return None
    excerpts = (_extract(smart, result["smart"], frames), _extract(variant, metadata, frames))
    meter = pyln.Meter(RATE)
    levels = [meter.integrated_loudness(x) for x in excerpts]
    if not np.isfinite(levels).all():
        return None
    for name, audio, level in zip(SIDE_FILES, excerpts, levels, strict=True):
        checkpoint()
        audio *= 10 ** ((min(levels) - level) / 20)
        sf.write(directory / f"{name}.wav", audio, RATE, subtype="PCM_16")
    return json.dumps(
        {
            "engine": mix.ENGINE,
            "plans": [chosen, asdict(other)],
            "frames": frames,
            "sources": digests,
            "partition": split_for_tracks(digests),
        },
        allow_nan=False,
    )


def begin(queue, key: UUID):
    with queue.condition, queue.database() as db:
        preview = queue.ready(key, "preview")
        if not preview.result.get("comparison"):
            raise HTTPException(409, "No validated alternative for this preview.")
        # Bound abandoned trials without retaining personal data for them.
        db.execute(
            "DELETE FROM trials WHERE rowid IN (SELECT rowid FROM trials "
            "WHERE owner=? AND choice IS NULL ORDER BY rowid DESC LIMIT -1 OFFSET 7)",
            (str(key),),
        )
        trial = str(uuid4())
        db.execute(
            "INSERT INTO trials(id,owner,first) VALUES(?,?,?)",
            (trial, str(key), secrets.randbelow(2)),
        )
    path = f"/api/v1/listen/{trial}/"
    return {"id": trial, "a": path + "a", "b": path + "b"}


@contextmanager
def listen(queue, trial: UUID, side: str):
    with queue.database() as db:
        row = db.execute(
            "SELECT owner, first FROM trials WHERE id=? AND choice IS NULL", (str(trial),)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Comparison expired.")
    with queue.stream(UUID(row[0]), SIDE_FILES[row[1] ^ int(side == "b")]) as path:
        yield path


def save(queue, response: Response):
    with queue.database() as db:
        changed = db.execute(
            "UPDATE trials SET listener=?,objective=?,choice=? WHERE id=? AND choice IS NULL",
            (str(response.listener), response.objective, response.choice, str(response.id)),
        ).rowcount
        if not changed:
            raise HTTPException(409, "Comparison expired or already rated.")


def split_for_tracks(digests: list[str]):
    """Reserve 20% of source hashes before pairing. Drop all crossing pairs.

    This deterministic split is for future offline evaluation only. A reversed
    pair, a repeated track or another render of the same inputs cannot leak.
    """
    groups = {"held-out" if int(d[:8], 16) % 5 == 0 else "train" for d in digests}
    return groups.pop() if len(groups) == 1 else "excluded"
