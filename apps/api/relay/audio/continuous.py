"""Stream a playlist by retaining just two sources and one validated transition."""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf

from ..planning.neighbors import start
from . import RATE, mix
from .analysis import Analysis
from .mix import JOIN, Transition
from .quality import _post_mix_level
from .stretch import CONTEXT, RAMP

BLOCK = RATE
MIN_BODY = RATE // 100


def _blocks(audio, checkpoint):
    for i in range(0, len(audio), BLOCK):
        checkpoint()
        yield i, audio[i : i + BLOCK]


def _body(samples, before, after, gains, write, checkpoint):
    """Crossfade at identical source times, consuming each native frame once."""
    peak = max(float(np.abs(chunk).max()) for _, chunk in _blocks(samples, checkpoint))
    ceiling = 0.89 / max(peak, 1e-9)
    left, right = (min(g, ceiling) for g in gains)
    width = min(JOIN, len(samples) // 2)
    fade = np.linspace(0, 1, width, dtype=np.float32)[:, None]
    for i, block in _blocks(samples, checkpoint):
        at = np.arange(i, i + len(block))[:, None]
        gain = left + (right - left) * at / max(1, len(samples) - 1)
        audio = block * gain.astype(np.float32)
        if before is not None and not i:
            audio[:width] = before[:width] * (1 - fade) + audio[:width] * fade
        if after is not None and i + len(audio) > len(samples) - width:
            # A splice can straddle the last two write blocks.
            offset = i - (len(samples) - width)
            where = slice(max(0, offset), offset + len(audio))
            part = audio[max(0, -offset) :]
            part += (after[-width:][where] - part) * fade[where]
        write(audio)


def _edge(a, b, aa, bb, options, previous, following, checkpoint):
    failures = []
    for p in mix._trials(options[0], options[1:]):
        checkpoint()
        try:
            audio, data = mix.render_variant(a, b, aa, bb, p, checkpoint, continuous=True)
            n = round(data["overlap"] * RATE)
            anchor = round(data["start"] * RATE)
            # Include both two-second ramps, or the complete declick for a cut.
            pad = round(RAMP * RATE) if p.tempo else (88 if not n else 0)
            lo, hi = anchor - pad, anchor + n + pad
            if p.tempo:
                # Account for exact output rounding by measuring back from the
                # unchanged ends of the same source excerpts used by _adaptive.
                origin = round((p.exit - CONTEXT) * RATE)
                stop = round(p.entry * RATE) + round((CONTEXT + p.overlap * p.rate_b) * RATE)
                leave, resume = origin + lo, stop - (len(audio) - hi)
            else:
                leave = round(p.end * RATE) - n - pad
                resume = round(p.entry * RATE) + n + pad
            if min(leave - previous, following - resume) < MIN_BODY:
                raise ValueError("Adjacent transitions leave insufficient native audio.")
            if lo < JOIN or hi + JOIN > len(audio):
                raise ValueError("Insufficient rendered context for a continuous splice.")
            return p, audio, data, lo, hi, pad, leave, resume, failures
        except ValueError as error:
            failures.append({"candidate_id": p.candidate_id, "reason": str(error)})
    raise ValueError(f"No continuous transition passed validation. {failures[-1]['reason']}")


def write_mix(
    path: Path,
    order: list[int],
    load: Callable[[int], tuple[np.ndarray, Analysis]],
    choices: list[tuple[Transition, ...]],
    checkpoint: Callable[[], None],
    max_bytes: int,
) -> dict:
    """Write peak-safe stereo PCM16 and return half-open output and source ranges."""
    if len(order) < 2 or len(choices) != len(order) - 1 or not all(choices):
        raise ValueError("Provide an adaptive transition for each adjacent pair.")
    if max_bytes < 44:
        raise ValueError("Full mix exceeds the available disk budget.")
    sources, transitions = [], []
    checkpoint()
    a, aa = load(order[0])
    previous = first = entry = 0
    before = gain = None
    with sf.SoundFile(path, "w", RATE, 2, format="WAV", subtype="PCM_16") as output:

        def write(block):
            if 44 + 4 * (output.tell() + len(block)) > min(max_bytes, 2**32 - 1):
                raise ValueError("Full mix exceeds the available disk budget or WAV limit.")
            if not np.isfinite(block).all() or np.max(np.abs(block)) >= 1:
                raise ValueError("Invalid or clipped audio in full mix.")
            output.write(block)

        def record(occurrence, end):
            sources.append(
                {
                    "id": occurrence,
                    "start_frame": first,
                    "end_frame": output.tell(),
                    "source_start_frame": entry,
                    "source_end_frame": end,
                }
            )

        for i, options in enumerate(choices):
            checkpoint()
            b, bb = load(order[i + 1])
            following = len(b)
            if i + 1 < len(choices):
                following = max(start(t) for t in choices[i + 1])
            p, audio, data, lo, hi, pad, leave, resume, failures = _edge(
                a, b, aa, bb, options, previous, following, checkpoint
            )
            gains = data["source_gains"]
            _body(
                a[previous:leave],
                before,
                audio[:lo],
                (gain or gains[0], gains[0]),
                write,
                checkpoint,
            )
            begin = output.tell() + pad
            for _, block in _blocks(audio[lo:hi], checkpoint):
                write(block)
            end = output.tell() - pad
            record(order[i], round(p.end * RATE))
            sources[-1]["end_frame"] = end
            transitions.append(
                {
                    "outgoing_id": order[i],
                    "incoming_id": order[i + 1],
                    "start_frame": begin,
                    "end_frame": end,
                    "overlap_frames": end - begin,
                    "bass_handoff_frame": (
                        begin + round(data["bass_handoff"] * RATE)
                        if "bass_handoff" in data
                        else None
                    ),
                    "exit_frame": round(p.exit * RATE),
                    "entry_frame": round(p.entry * RATE),
                    "incoming_end_frame": round(p.incoming_end * RATE),
                    "outgoing_end_frame": round(p.end * RATE),
                    "candidate_id": p.candidate_id,
                    "technique": p.technique,
                    "auto_dj": p.auto_dj,
                    "section_model": p.section_model,
                    "section_score": p.section_score,
                    "incoming_level_change_db": p.incoming_level_change_db,
                    "skipped_out_seconds": p.skipped_out,
                    "skipped_in_seconds": p.skipped_in,
                    "bars": p.bars,
                    "rate_a": p.rate_a,
                    "rate_b": p.rate_b,
                    "tempo": p.tempo,
                    "reason": p.reason,
                    "fallback_reason": failures[0]["reason"] if failures else p.fallback_reason,
                    "attempts": failures,
                }
            )
            before, gain = audio[hi : hi + JOIN].copy(), gains[1]
            previous, first, entry = resume, begin, round(p.entry * RATE)
            a, aa = b, bb
            del block, audio
        _body(a[previous:], before, None, (gain, gain), write, checkpoint)
        record(order[-1], len(a))
        frames = output.tell()
    if any(edge["auto_dj"] for edge in transitions):
        with sf.SoundFile(path) as rendered:
            for edge in transitions:
                if edge["auto_dj"]:
                    checkpoint()
                    stop = edge["end_frame"]
                    start_frame = max(0, stop - 2 * RATE)
                    rendered.seek(start_frame)
                    block = rendered.read(stop - start_frame + 2 * RATE, dtype="float32")
                    edge["rendered_level_change_db"] = _post_mix_level(block, stop - start_frame)
    return {
        "version": mix.ENGINE,
        "rate": RATE,
        "frames": frames,
        "order": order,
        "sources": sources,
        "transitions": transitions,
    }
