"""Time one full-size synthetic playlist per process, excluding source analysis."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from relay.audio.analysis import Analysis, Section
from relay.audio.stretch import available
from relay.planning.playlist import PlanRequest, Source, build_plan
from relay.planning.sequence import DEFAULT_CUTOFF, MAX_ENTRIES


def source(index):
    bpm = 112 + (index * 17 % 41)
    beats = [i * 60 / bpm for i in range(96)]
    section = Section(bpm, beats, beats[::4], 1, 1, 1, supported=[True] * len(beats))
    duration = 96 * 60 / bpm
    return Source(Analysis(section, section, 0, duration), duration)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--optimize", action="store_true")
    args = parser.parse_args()
    sources = [source(i) for i in range(MAX_ENTRIES)]
    request = PlanRequest(
        analysis_id=UUID(int=0),
        entries=[{"id": i, "source": i} for i in range(len(sources))],
        preserve=not args.optimize,
        adaptive=args.adaptive,
    )
    print(f"{len(sources)} sources, Rubber Band={available()}, {args}", flush=True)
    start = perf_counter()
    result = build_plan(request, sources, DEFAULT_CUTOFF, lambda _: None)
    elapsed = perf_counter() - start
    if sys.platform == "win32":
        peak = subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                f"(Get-Process -Id {os.getpid()}).PeakWorkingSet64",
            ]
        )
        print(f"Process peak working set: {int(peak) / 2**20:.1f} MiB")
    assert sorted(result["order"]) == list(range(len(sources)))
    assert len(result["edges"]) == len(sources) - 1
    assert result["total"] >= result["baseline"]
    print(
        f"{result['method']}: {elapsed:.3f} s, score {result['baseline']:.2f} -> {result['total']:.2f}"
    )


if __name__ == "__main__":
    main()
