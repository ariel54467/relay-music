"""Measure the original, fixed, legacy and adaptive demo previews from final WAVs."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from relay.audio import RATE
from relay.audio.analysis import analyze
from relay.audio.decode import decode
from relay.audio.fixtures import create
from relay.audio.mix import ENGINE, render
from relay.audio.stretch import available
from relay.jobs import WORKSPACE
from relay.planning.adaptive import ranked
from relay.planning.neighbors import safe_retries
from relay.planning.settings import CueSettings
from scipy.signal import find_peaks


def attacks(samples, start, beats):
    """Detect percussion first, then compare to the 120/122 BPM fixture midpoint."""
    hop = 44
    change = abs(np.diff(samples.mean(axis=1)))
    envelope = np.maximum.reduceat(change, np.arange(0, len(change), hop))
    hits, _ = find_peaks(envelope, distance=335, height=0.035)
    times = hits * hop / RATE
    expected = start + np.arange(beats) * 60 / 121
    errors = abs(expected[:, None] - times[None, :]).min(axis=1, initial=np.inf) * 1000
    matched = errors[errors <= 60]
    return {
        "reference_bpm": 121,
        "beats": beats,
        "missed": beats - len(matched),
        "median_ms": round(float(np.median(matched)), 3) if len(matched) else None,
        "max_ms": round(float(matched.max()), 3) if len(matched) else None,
    }


def readback(root, result, key):
    samples, rate = sf.read(root / f"{key}.wav")
    if rate != RATE or samples.shape[1] != 2 or not np.isfinite(samples).all():
        raise ValueError("Invalid preview format or samples.")
    clip = result[key]
    plan = result["plan"] if key == "smart" else None
    synced = plan and plan["tempo"]
    return {
        "duration_s": round(len(samples) / rate, 4),
        "overlap_s": round(clip["overlap"], 4),
        "peak": round(float(np.max(abs(samples))), 5),
        "lufs": round(float(pyln.Meter(rate).integrated_loudness(samples)), 3),
        "target_bpm": plan["tempo"] if synced else None,
        "attacks": attacks(samples, clip["start"], (plan["bars"] or 4) * 4) if synced else None,
    }


def benchmark(root):
    signals = []
    for i in (0, 1):
        source = root / f"{i}.wav"
        create(source, i)
        signals.append(decode(source)[0])
        source.unlink()
    report = {"engine": ENGINE, "rubber_band": available(), "fixture": "Afterglow to Nightfall"}
    start = perf_counter()
    analyses = [analyze(y) for y in signals]
    report["analysis_s"] = round(perf_counter() - start, 3)
    for mode in ("legacy", "adaptive"):
        start = perf_counter()
        plan, alternatives = None, ()
        if mode == "adaptive":
            options = ranked(
                *analyses,
                *(len(y) / RATE for y in signals),
                CueSettings(adaptive=True),
                outgoing_id="0",
                incoming_id="1",
            )
            plan = options[0]
            alternatives = safe_retries(plan, options)
        result = render(
            *signals, *analyses, root, planned=plan, alternatives=alternatives, max_bytes=WORKSPACE
        )
        elapsed = perf_counter() - start
        report[mode] = {
            "plan_and_three_previews_s": round(elapsed, 3),
            "method": result["plan"]["method"],
            "rejections": result.get("quality", {}).get("attempts"),
            **readback(root, result, "smart"),
        }
        if mode == "adaptive":
            for key in ("original", "fixed"):
                report[key] = readback(root, result, key)
    return report


if __name__ == "__main__":
    scratch = Path(__file__).resolve().parents[1] / ".relay"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="benchmark-") as workspace:
        print(json.dumps(benchmark(Path(workspace)), indent=2, allow_nan=False))
