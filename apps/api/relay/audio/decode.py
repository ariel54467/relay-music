import os
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from . import RATE

MAX_SECONDS = int(os.getenv("RELAY_MAX_SECONDS", "360"))


def decode(path: Path) -> tuple[np.ndarray, list[str]]:
    try:
        with sf.SoundFile(path) as source:
            if source.format not in {"WAV", "WAVEX", "MP3", "FLAC"}:
                raise ValueError("Choose a WAV, MP3 or FLAC file.")
            if source.channels not in (1, 2) or not 8000 <= source.samplerate <= 192000:
                raise ValueError("Use mono or stereo audio sampled at 8–192 kHz.")
            sr = source.samplerate
            if source.frames > MAX_SECONDS * sr:
                raise ValueError(f"Choose a track no longer than {MAX_SECONDS} seconds.")
            y = source.read(MAX_SECONDS * sr + 1, dtype="float32", always_2d=True)
    except (sf.LibsndfileError, OSError) as exc:
        raise ValueError("Cannot decode this file. Try a different WAV, MP3 or FLAC.") from exc
    if len(y) < 12 * sr or len(y) > MAX_SECONDS * sr:
        raise ValueError(f"Choose a track between 12 and {MAX_SECONDS} seconds long.")
    source_peak = np.max(np.abs(y))
    if not np.isfinite(source_peak):
        raise ValueError("Invalid audio samples. Re-export the file.")
    if sr != RATE:
        y = soxr.resample(y, sr, RATE)
    peak = np.max(np.abs(y))
    if not np.isfinite(peak):
        raise ValueError("Invalid audio samples. Re-export the file.")
    if peak <= 0.0001:
        raise ValueError("This track is silent. Choose a file with audible music.")
    warnings = []
    if max(source_peak, peak) >= 0.9999:
        warnings.append("Near full scale. Check the source for clipping.")
    if peak > 1:
        y /= peak
    return (np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y), warnings
