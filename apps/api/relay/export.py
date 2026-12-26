"""One immutable adaptive plan drives local WAV and JSON export."""

import json
from dataclasses import dataclass
from hashlib import file_digest
from math import ceil
from uuid import UUID

from .audio import RATE
from .audio.decode import decode
from .audio.fixtures import DEMO_ORDER, create
from .audio.mix import ENGINE, Transition
from .planning.adaptive import ranked
from .planning.neighbors import safe_retries
from .planning.settings import CueSettings

SHEET_LIMIT = 2 * 1024**2


@dataclass(frozen=True)
class Export:
    plan_id: UUID
    analysis_id: UUID
    tracks: list[dict]
    order: list[int]
    sources: list[int]
    edges: list[Transition]
    settings: list[CueSettings]

    @property
    def wav_limit(self):
        # Overlap removes time. Two opposite 5% ramps add at most 100 ms.
        frames = sum(ceil(self.tracks[i]["duration"] * RATE) for i in self.sources)
        return 44 + 4 * (frames + len(self.edges) * RATE)

    def process(self, task, directory, cached_analysis, report):
        from .audio.continuous import write_mix

        analyses = {}
        for i, track in enumerate(self.tracks):
            task.checkpoint()
            if not task.demo:
                with (directory / f"input-{i}").open("rb") as source:
                    if file_digest(source, "sha256").hexdigest() != track["sha256"]:
                        raise ValueError(f"Source {i + 1} changed. Analyze the playlist again.")
            if i in self.sources:
                analyses[i] = cached_analysis(track["sha256"])
                if analyses[i] is None:
                    raise ValueError("Playlist analysis expired. Analyze again.")
        positions = dict(zip(self.order, self.sources, strict=True))

        def load(occurrence):
            i = positions[occurrence]
            item = task.job.files[i]
            item.status = "decoding"
            report(f"Loading track {self.order.index(occurrence) + 1} of {len(self.order)}")
            if task.demo:
                path = directory / "source.wav"
                create(path, DEMO_ORDER[i])
                with path.open("rb") as source:
                    if file_digest(source, "sha256").hexdigest() != self.tracks[i]["sha256"]:
                        raise ValueError("The demo changed. Analyze the playlist again.")
            else:
                path = directory / f"input-{i}"
            audio, item.warnings = decode(path)
            if task.demo:
                path.unlink()
            item.status = "ready"
            task.checkpoint()
            return audio, analyses[i]

        choices = []
        for index, chosen in enumerate(self.edges):
            task.checkpoint()
            a, b = self.sources[index : index + 2]
            options = ranked(
                analyses[a],
                analyses[b],
                self.tracks[a]["duration"],
                self.tracks[b]["duration"],
                self.settings[index],
                outgoing_id=chosen.outgoing_id,
                incoming_id=chosen.incoming_id,
            )
            previous = self.edges[index - 1] if index else None
            following = self.edges[index + 1] if index + 1 < len(self.edges) else None
            choices.append((chosen, *safe_retries(chosen, options, previous, following)))
        sheet = write_mix(
            directory / "mix.wav", self.order, load, choices, task.checkpoint, self.wav_limit
        )
        task.checkpoint()
        for i, item in enumerate(task.job.files):
            (directory / f"input-{i}").unlink(missing_ok=True)
            if item.status == "queued":
                item.status = "skipped"
        sheet.update(
            version=ENGINE,
            plan_id=str(self.plan_id),
            order=self.order,
            names=[self.tracks[i]["name"] for i in self.sources],
        )
        encoded = json.dumps(sheet, ensure_ascii=False, allow_nan=False, indent=2).encode()
        if len(encoded) > SHEET_LIMIT:
            raise ValueError("Cue sheet exceeded the reserved space.")
        (directory / "cues.json").write_bytes(encoded)
        root = f"/api/v1/exports/{task.job.id}"
        return {
            "wav": root + "/mix.wav",
            "cues": root + "/cues.json",
            "frames": sheet["frames"],
            "plan_id": str(self.plan_id),
        }
