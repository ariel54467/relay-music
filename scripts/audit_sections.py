"""Evaluate the actual Auto DJ exit shortlist without supplying a true bar grid."""

import json
import os
import sys
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from unittest.mock import patch

from pydantic import TypeAdapter
from relay.audio import boundary_model
from relay.audio.analysis import Analysis, Section, section
from relay.planning.adaptive import _auto_exits
from section_corpus import ROOT, SR, generate

CACHE = ROOT / ".relay/section-audit-v3.json"
codec = TypeAdapter(Section)


def prepare():
    samples = []
    CACHE.parent.mkdir(exist_ok=True)
    for seed in range(8000, 8030):
        y, lead, beat, bar = generate(seed, seed % 2 == 0)
        samples.append(
            {
                "duration": len(y) / SR,
                "truth": None if bar is None else lead + 4 * beat * bar,
                "section": codec.dump_python(section(y, 0), mode="json"),
            }
        )
    CACHE.write_text(json.dumps(samples, allow_nan=False), encoding="utf-8")


def audit(model):
    changes = first = top_three = controls = alarms = 0
    with patch.object(boundary_model, "MODEL", model):
        for row in json.loads(CACHE.read_text(encoding="utf-8")):
            s = codec.validate_python(row["section"])
            track = Analysis(s, s, 0, row["duration"])
            exits = _auto_exits(track, s)
            if row["truth"] is None:
                controls += 1
                alarms += any((value or 0) >= 0.5 for _, _, _, value in exits)
                continue
            changes += 1
            hits = [abs(t - row["truth"]) <= 0.5 for t, *_ in exits]
            first += int(bool(hits and hits[0]))
            top_three += any(hits)
    return {
        "changes": changes,
        "first": first,
        "shortlist": top_three,
        "controls": controls,
        "model_alarms": alarms if model else None,
    }


if __name__ == "__main__":
    if not CACHE.exists() or "--refresh" in sys.argv:
        prepare()
    print("Rules:", audit(None))
    print("Active:", audit(boundary_model.MODEL))
