"""Tonal, energy and timbre evidence for a mono intro or outro."""

from dataclasses import dataclass
from functools import cached_property, lru_cache, partial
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
BIN_SECONDS = 0.5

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
class Frame:
    """Half-second measurements. Optional annotations have no built-in detector."""

    rms: float
    k_power: float | None
    attacks: int
    bands: tuple[float, ...]
    chroma: tuple[float, ...]
    centroid_hz: float
    mfcc: tuple[float, ...]
    confidence: float
    vocal: float | None = None
    vocal_confidence: float = 0
    emotion: float | None = None
    emotion_confidence: float = 0


@dataclass(frozen=True)
class Features:
    chroma: tuple[float, ...]
    key: Key | None
    rms: tuple[float, ...]
    loudness_lufs: float | None
    onset_density: float
    centroid_hz: float
    mfcc: tuple[float, ...]
    frames: tuple[Frame, ...] = ()
    seconds: float = 0

    @cached_property
    def section_score(self):
        from .boundary_model import predict

        return lru_cache(maxsize=160)(partial(predict, self.frames))

    @cached_property
    def boundary_change(self):
        # Playlist pair searches revisit the same boundaries for each neighbor.
        from .local import _change

        return lru_cache(maxsize=320)(partial(_change, self.frames, robust=True))

    @cached_property
    def window(self):
        # Cache only on the owner. A completed job need not keep a track alive.
        from .local import summarize

        return lru_cache(maxsize=48)(partial(summarize, self.frames, self.seconds))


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


def _frames(y, spectrum, centroid, mfcc, active, attacks, block_lufs):
    """Pool existing transforms, without re-running the STFT per candidate."""
    sr = ANALYSIS_RATE
    size = int(BIN_SECONDS * sr)
    limits = np.searchsorted(np.fft.rfftfreq(FFT, 1 / sr), [150, 300, 2500])
    powers = np.add.reduceat(np.square(spectrum), np.r_[0, limits], axis=0)
    for i, start in enumerate(range(0, len(y), size)):
        stop = min(start + size, len(y))
        cols = slice((start + FRAME - 1) // FRAME, (stop + FRAME - 1) // FRAME)
        mask = active[cols]
        bands = powers[:, cols].sum(axis=1)
        bands /= max(float(bands.sum()), 1e-20)
        # Meter supplies 400 ms K-weighted blocks every 100 ms. Keep only
        # blocks fully within the bin and pool in the power domain.
        blocks = block_lufs[5 * i : 5 * i + 2]
        power = float(np.mean(10 ** ((blocks + 0.691) / 10))) if blocks.size else None
        observed = mask.any()
        yield Frame(
            float(np.sqrt(np.mean(y[start:stop] ** 2))),
            power,
            int(np.count_nonzero((attacks >= start) & (attacks < stop))),
            tuple(bands.tolist()),
            tuple(pitch_profile(spectrum[:, cols][:, mask]).tolist()) if observed else (0.0,) * 12,
            float(centroid[cols][mask].mean()) if observed else 0,
            tuple(mfcc[:, cols][:, mask].mean(axis=1).tolist()) if observed else (0.0,) * 12,
            float(mask.mean()) if observed else 0,
        )


def extract(y: np.ndarray, onset: np.ndarray, hop: int, *, local: bool = True) -> Features | None:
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
    attacks = detected[onset[detected] >= MIN_ATTACK] * hop
    meter = pyln.Meter(sr)
    level = meter.integrated_loudness(y) if len(y) >= 0.4 * sr else None
    frames = (
        tuple(
            _frames(
                y, spectrum, centroid, mfcc, active, attacks, np.array(meter.blockwise_loudness)
            )
        )
        if local
        else ()
    )
    return Features(
        tuple(chroma.tolist()),
        estimate_key(chroma),
        tuple(rms.tolist()),
        float(level) if level is not None and isfinite(level) else None,
        len(attacks) * sr / len(y),
        float(centroid[active].mean()),
        tuple(mfcc[:, active].mean(axis=1).tolist()),
        frames,
        len(y) / sr,
    )
