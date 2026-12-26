"""Compare delivered preview and export passages on Relay's generated demo pair."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import numpy as np
import soundfile as sf
from relay.audio import RATE
from relay.audio.analysis import analyze
from relay.audio.continuous import JOIN, write_mix
from relay.audio.decode import decode
from relay.audio.fixtures import create
from relay.audio.mix import render
from relay.audio.stretch import RAMP
from relay.planning.adaptive import ranked
from relay.planning.settings import SYNC, CueSettings


def compare(root, scratch, tracks, plan):
    result = render(*[t[0] for t in tracks], *[t[1] for t in tracks], scratch, planned=plan)
    path = scratch / "mix.wav"
    sheet = write_mix(path, [0, 1], tracks.__getitem__, [(plan,)], lambda: None, 64 * 1024**2)
    edge = sheet["transitions"][0]
    width = edge["overlap_frames"]
    pad = round(RAMP * RATE)
    margin = pad + RATE
    frames = width + 2 * margin

    def excerpt(file, anchor):
        if anchor < margin:
            raise ValueError("Missing lead-in")
        audio, rate = sf.read(file, start=anchor - margin, frames=frames)
        if rate != RATE or audio.shape != (frames, 2):
            raise ValueError("Incomplete stereo passage")
        return audio

    preview = excerpt(scratch / "smart.wav", round(result["smart"]["start"] * RATE))
    exported = excerpt(path, edge["start_frame"])
    # The preview shares mastering with two references. Fit one stereo gain
    # over the overlap only, leaving timing and the two splice regions untouched.
    center = slice(margin, margin + width)
    gain = np.sum(exported[center] * preview[center]) / np.sum(exported[center] ** 2)
    if not np.isfinite(gain) or gain <= 0:
        raise ValueError("Invalid gain")
    preview /= max(1, gain)
    exported *= min(1, gain)
    for name, signal in (("preview", preview), ("export", exported)):
        sf.write(root / f"{plan.technique}-{name}.wav", signal, RATE, subtype="PCM_24")
    delta = preview - exported
    start = margin - pad
    stop = margin + width + pad

    def residual(region):
        return round(float(np.sqrt(np.mean(delta[region] ** 2)) * 32768), 4)

    return {
        "candidate": plan.candidate_id,
        "export_gain_to_preview": float(gain),
        "overlap_seconds": width / RATE,
        "rms_error_pcm16_units": {
            "entry_join": residual(slice(start - JOIN, start)),
            "entry_ramp": residual(slice(start, margin)),
            "overlap": residual(center),
            "exit_ramp": residual(slice(stop - pad, stop)),
            "exit_join": residual(slice(stop, stop + JOIN)),
        },
    }


def review(root, scratch):
    tracks = []
    for index in (0, 1):
        source = scratch / f"{index}.wav"
        create(source, index)
        signal = decode(source)[0]
        tracks.append((signal, analyze(signal)))
    options = ranked(
        *(t[1] for t in tracks),
        *(len(t[0]) / RATE for t in tracks),
        CueSettings(adaptive=True, bars=4),
        outgoing_id="0",
        incoming_id="1",
    )
    report = {}
    for method in SYNC:
        plan = next((p for p in options if p.technique == method), None)
        if plan is None:
            report[method] = {"unavailable": "No eligible four-bar candidate"}
            continue
        report[method] = compare(root, scratch, tracks, plan)
    return report


if __name__ == "__main__":
    workspace = ROOT / ".relay"
    workspace.mkdir(exist_ok=True)
    output = Path(mkdtemp(dir=workspace, prefix="splice-review-"))
    with TemporaryDirectory(dir=output) as temp:
        data = review(output, Path(temp))
    summary = json.dumps(data, indent=2, allow_nan=False)
    (output / "report.json").write_text(summary, encoding="utf-8")
    print(output, summary, sep="\n")
