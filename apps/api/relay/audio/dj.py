"""Stereo three-band DJ automation on the rendered overlap clock."""

import numpy as np
from scipy.signal import butter, sosfiltfilt

from . import RATE

LOW = 180
HIGH = 2500


def _lowpass(signal, hz):
    sos = butter(4, hz, fs=RATE, output="sos")
    return sosfiltfilt(sos, signal, axis=0).astype(np.float32)


def _handoff(left, right, bars):
    """Favor a full-bar change in bass energy near the middle of a long mix."""
    if not bars or bars < 8:
        return 0.5

    def energy(x):
        starts = np.rint(np.arange(bars + 1) * len(x) / bars).astype(int)
        power = np.add.reduceat(np.mean(x * x, axis=1), starts[:-1]) / np.diff(starts)
        return 10 * np.log10(power + 1e-8)

    # A bass line ending or beginning is a useful cue. Avoid chasing small
    # level fluctuations and constrain the move to the central half.
    fall = -np.diff(energy(left))
    rise = np.diff(energy(right))
    positions = np.arange(1, bars) / bars
    evidence = np.maximum(fall, 0) + np.maximum(rise, 0)
    merit = evidence.clip(max=18) - 24 * abs(positions - 0.5)
    merit[abs(positions - 0.5) > 0.25] = -np.inf
    best = int(np.argmax(merit))
    return float(positions[best]) if merit[best] > 3 else 0.5


def _curve(position):
    t = np.clip(position, 0, 1)
    return t * t * (3 - 2 * t) * (np.pi / 2)


def _gains(x, y, angle):
    """Attenuate constructive summation without boosting phase cancellations."""
    a, b = np.cos(angle), np.sin(angle)
    # Use one linked measurement per band to avoid chasing individual kicks.
    xx = np.mean(x * x, dtype=np.float64)
    yy = np.mean(y * y, dtype=np.float64)
    xy = np.mean(x * y, dtype=np.float64)
    if xy > 0:
        target = a * a * xx + b * b * yy
        trim = np.sqrt((target + 1e-12) / (target + 2 * a * b * xy + 1e-12))
        a *= trim
        b *= trim
    return a, b


def blend(a, b, plan):
    """Write isolated post-fader layers in place. Return the bass cue in seconds."""
    u = np.linspace(0, 1, len(a), dtype=np.float32)[:, None]
    lows = _lowpass(a, LOW), _lowpass(b, LOW)
    bars = (plan.bars or 4) if plan.tempo else None
    pivot = _handoff(*lows, bars)
    # Land on the incoming downbeat with its kick intact. At native tempo,
    # use a symmetric handoff and shorten the time both melodies compete.
    if bars:
        width = 1 / (bars * 4)
        bass = _curve((u - pivot + width) / width)
    else:
        bass = _curve((u - pivot + 0.05) / 0.1)
    harmony = plan.score.components.get("harmony")
    narrow = not bars or (harmony is not None and harmony < 0.5)
    span = min(0.16 if narrow else 0.35, pivot * 0.9, (1 - pivot) * 0.9)
    middle = _curve((u - pivot + span) / (2 * span))
    # Introduce percussion early and hold the top end through the bass swap.
    high = (_curve(u / (pivot * 0.6)) + _curve((u - 0.4 - pivot * 0.6) / ((1 - pivot) * 0.6))) / 2
    upper = _lowpass(a, HIGH), _lowpass(b, HIGH)
    highs = a - upper[0], b - upper[1]
    mids = upper[0] - lows[0], upper[1] - lows[1]
    a.fill(0)
    b.fill(0)
    for (x, y), angle in ((lows, bass), (mids, middle), (highs, high)):
        outgoing, incoming = _gains(x, y, angle)
        a += x * outgoing
        b += y * incoming
    return pivot * len(a) / RATE
