"""Pitch-preserving, stereo-linked processing with FFmpeg's Rubber Band filter."""

import os
import subprocess
from functools import lru_cache

import imageio_ffmpeg
import numpy as np

from . import RATE

RAMP = 2.0
# Leave room for the ramp and for a small offset between the final bar and EOF.
CONTEXT = 6.25


@lru_cache
def available():
    try:
        result = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-filters"],
            check=False,
            capture_output=True,
            timeout=10,
        )
        return result.returncode == 0 and b"rubberband" in result.stdout
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def stretch(y: np.ndarray, rate: float, incoming: bool) -> np.ndarray:
    """Map two output seconds of linear tempo ramp to source time.

    'rate' is target BPM / native BPM. FFmpeg command timestamps run on
    the source clock. Padding protects the entry transient and fade tail.
    """
    # Long windows kept stereo transients aligned in the acceptance fixtures.
    # Some FFmpeg builds truncate too much of the tail at particular rates.
    for window in ("long", "standard"):
        audio = _attempt(y, rate, incoming, window)
        if audio is not None:
            return audio
    raise ValueError("Stretch output length outside tolerance.")


def _attempt(y: np.ndarray, rate: float, incoming: bool, window: str) -> np.ndarray | None:
    pad = round(0.45 * RATE)
    padded = np.pad(y, ((pad, pad), (0, 0)))
    if incoming:
        origin, first, last = pad / RATE + len(y) / RATE - CONTEXT, rate, 1.0
    else:
        origin, first, last = pad / RATE + CONTEXT - RAMP * (1 + rate) / 2, 1.0, rate
    commands = []
    for fraction in np.linspace(0, 1, 41):
        value = first + (last - first) * fraction
        at = origin + RAMP * fraction * (first + value) / 2
        commands.append(f"{at:.6f} rubberband tempo {value:.8f}")
    chain = (
        "asetnsamples=n=512:p=0,asendcmd=c='"
        + ";".join(commands)
        + f"',rubberband=tempo={first:.8f}:channels=together"
        + f":transients=mixed:phase=independent:window={window}"
    )
    fmt = ["-f", "f32le", "-ar", str(RATE), "-ac", "2"]
    result = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin",
            "-loglevel",
            "error",
            *fmt,
            "-i",
            "pipe:0",
            "-af",
            chain,
            *fmt,
            "pipe:1",
        ],
        input=y_bytes(padded),
        capture_output=True,
        timeout=45,
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    audio = np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2)
    before = round(pad / first)
    length = round(
        (len(y) / RATE - CONTEXT) / rate * RATE + RATE * (CONTEXT + (1 - rate) * RAMP / 2)
    )
    if abs(len(audio) - (before + length + round(pad / last))) > 0.09 * RATE:
        return None
    excerpt = audio[before : before + length]
    if len(excerpt) != length or not np.isfinite(excerpt).all():
        return None
    return excerpt.copy()


def y_bytes(samples):
    return np.ascontiguousarray(samples, dtype="<f4").tobytes()
