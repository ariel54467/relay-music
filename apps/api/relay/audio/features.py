"""Tonal, energy and timbre evidence for a mono intro or outro."""

from dataclasses import dataclass
from math import isfinite

import librosa
import numpy as np
import pyloudnorm as pyln

from . import RATE

ANALYSIS_RATE = RATE // 2
FRAME = 2048
FFT = 8192
NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# Average positive log-mel change. Small fluctuations in a held chord are not attacks.
MIN_ATTACK = 0.5

# Krumhansl–Kessler pitch-class profiles in C, rotated through all tonics.
PROFILES = (
    (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88),
    (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17),
)
TEMPLATES = np.array([np.roll(p, root) for p in PROFILES for root in range(12)])
TEMPLATES -= TEMPLATES.mean(axis=1, keepdims=True)
TEMPLATES /= np.linalg.norm(TEMPLATES, axis=1, keepdims=True)


@dataclass(frozen=True)
class Key:
    tonic: int
    mode: str
    confidence: float

    @property
    def name(self) -> str:
        return f"{NOTES[self.tonic]} {self.mode}"


@dataclass(frozen=True)
class Features:
    chroma: tuple[float, ...]
    key: Key | None
    rms: tuple[float, ...]
    loudness_lufs: float | None
    onset_density: float
    centroid_hz: float
    mfcc: tuple[float, ...]


def estimate_key(chroma: np.ndarray) -> Key | None:
    """Abstain for flat, single-note, poorly fitting or tied pitch profiles."""
    if not np.isfinite(chroma).all() or chroma.sum() <= 0:
        return None
    profile = chroma / chroma.sum()
    if profile.max() < 0.15 or np.count_nonzero(profile >= 0.08) < 3:
        return None
    centered = profile - profile.mean()
    correlations = TEMPLATES @ (centered / np.linalg.norm(centered))
    best = int(correlations.argmax())
    fit = correlations[best]
    gap = fit - np.partition(correlations, -2)[-2]
    if fit < 0.55 or gap < 0.04:
        return None
    confidence = min(1.0, fit, gap / 0.20)
    return Key(best % 12, "major" if best < 12 else "minor", float(confidence))


def pitch_profile(spectrum: np.ndarray) -> np.ndarray:
    # Accumulate prominent peaks only. Suppress sub-bass kicks and broadband attacks.
    hz = np.fft.rfftfreq(FFT, 1 / ANALYSIS_RATE)
    bins = np.flatnonzero((hz >= 100) & (hz <= 3000))
    band = spectrum[bins]
    peaks = (
        (band > spectrum[bins - 1])
        & (band >= spectrum[bins + 1])
        & (band >= 0.1 * band.max(axis=0))
    )
    pitches = np.rint(librosa.hz_to_midi(hz[bins])).astype(int) % 12
    chroma = np.bincount(pitches, weights=(band * peaks).sum(axis=1), minlength=12)
    return chroma / chroma.sum() if chroma.sum() else chroma


def extract(y: np.ndarray, onset: np.ndarray, hop: int) -> Features | None:
    sr = ANALYSIS_RATE
    rms = librosa.feature.rms(y=y, frame_length=FRAME, hop_length=FRAME)[0]
    active = rms > rms.max() * 0.01
    if not active.any():
        return None
    spectrum = np.abs(librosa.stft(y, n_fft=FFT, hop_length=FRAME))
    chroma = pitch_profile(spectrum[:, active])
    centroid = librosa.feature.spectral_centroid(S=spectrum, sr=sr)[0]
    mel = librosa.feature.melspectrogram(S=spectrum**2, sr=sr, n_fft=FFT, n_mels=64)
    # Discard coefficient zero so gain alone does not dictate timbre.
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(mel), n_mfcc=13)[1:]
    detected = librosa.onset.onset_detect(onset_envelope=onset, sr=sr, hop_length=hop)
    count = np.count_nonzero(onset[detected] >= MIN_ATTACK)
    level = pyln.Meter(sr).integrated_loudness(y) if len(y) >= 0.4 * sr else None
    return Features(
        tuple(chroma.tolist()),
        estimate_key(chroma),
        tuple(rms.tolist()),
        float(level) if level is not None and isfinite(level) else None,
        count * sr / len(y),
        float(centroid[active].mean()),
        tuple(mfcc[:, active].mean(axis=1).tolist()),
    )
