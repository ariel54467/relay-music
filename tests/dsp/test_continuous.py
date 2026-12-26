"""Check native source clocks against physical samples in an exported file."""

from concurrent.futures import CancelledError
from dataclasses import replace

import numpy as np
import pytest
import soundfile as sf
from relay.audio import RATE
from relay.audio.analysis import Analysis, Section
from relay.audio.continuous import write_mix
from relay.planning.adaptive import ranked
from relay.planning.settings import CueSettings


@pytest.mark.parametrize("incoming", [False, True])
def test_preview_matches_streamed_join_in_both_directions(incoming):
    from relay.audio.continuous import JOIN, _body
    from relay.audio.mix import _preview_context
    from relay.audio.stretch import RAMP

    rng = np.random.default_rng(42)
    overlap = 4 * RATE
    body = RATE + 257
    length = body + round(RAMP * RATE) + overlap
    native = rng.uniform(-0.2, 0.2, (length + 123, 2)).astype("float32")
    warped = rng.uniform(-0.2, 0.2, (length, 2)).astype("float32")
    blocks = []
    if incoming:
        _body(native[-body:], warped[-body:][:JOIN], None, (1, 1), blocks.append, lambda: None)
        expected = np.concatenate([warped[:-body], *blocks])
    else:
        _body(native[:body], None, warped[:body], (1, 1), blocks.append, lambda: None)
        expected = np.concatenate([*blocks, warped[body:]])
    actual = _preview_context(native, warped, overlap, incoming)
    np.testing.assert_allclose(actual, expected, atol=1e-7)


def fixture():
    order = [21, 9, 23]
    size = 12 * RATE + 257
    section = Section(None, [], [])
    analysis = Analysis(section, section, 0, size / RATE)
    rng = np.random.default_rng(42)
    sources = {i: rng.uniform(-0.2, 0.2, (size, 2)).astype("float32") for i in order}

    def load(i):
        return sources[i], analysis

    def transition(technique):
        return ranked(
            analysis,
            analysis,
            size / RATE,
            size / RATE,
            CueSettings(
                adaptive=True, technique=technique, fade=2 if technique == "native" else None
            ),
            outgoing_id="left",
            incoming_id="right",
        )[0]

    return order, sources, load, transition("native"), transition("cut")


def test_auto_dj_measures_delivered_handover(tmp_path):
    ids, _, load, fade, _ = fixture()
    path = tmp_path / "auto.wav"
    sheet = write_mix(path, ids[:2], load, [(replace(fade, auto_dj=True),)], lambda: None, 10**7)
    samples, sr = sf.read(path)
    edge = sheet["transitions"][0]
    stop = edge["end_frame"]
    ratio = np.mean(samples[stop : stop + 2 * sr] ** 2) / np.mean(
        samples[stop - 2 * sr : stop] ** 2
    )
    assert edge["rendered_level_change_db"] == pytest.approx(10 * np.log10(ratio))


def test_three_source_frames_on_delivered_pcm(tmp_path):
    ids, sources, load, fade, cut = fixture()
    path = tmp_path / "mix.wav"
    n = len(sources[ids[0]])
    # A bad first trial must never appear as the delivered transition.
    broken = replace(fade, rate_a=1.2, candidate_id="unsafe")
    sheet = write_mix(path, ids, load, [(broken, fade), (cut,)], lambda: None, 10**7)
    samples, sr = sf.read(path)
    assert sr == RATE and np.max(abs(samples)) < 0.9
    assert len(samples) == sheet["frames"] == 3 * n - 2 * RATE
    first, second = sheet["transitions"]
    assert first["attempts"][0]["candidate_id"] == "unsafe"
    assert first["technique"] == "native" and second["technique"] == "cut"
    assert (first["start_frame"], first["end_frame"]) == (n - 2 * RATE, n)
    assert (second["start_frame"], second["end_frame"]) == (2 * n - 2 * RATE,) * 2
    assert np.max(abs(samples[second["start_frame"] - 1 : second["start_frame"] + 1])) < 1e-4
    for row in sheet["sources"]:
        start, end = row["start_frame"], row["end_frame"]
        assert end - start == n
        segment = samples[start + 3 * RATE : end - 3 * RATE]
        reference = sources[row["id"]][3 * RATE : -3 * RATE]
        for channel in (0, 1):
            assert np.corrcoef(reference[:, channel], segment[:, channel])[0, 1] > 0.9999


def test_disk_bounds_and_cooperative_cancel(tmp_path):
    ids, _, load, fade, cut = fixture()
    path = tmp_path / "mix.wav"
    with pytest.raises(ValueError, match="disk budget"):
        write_mix(path, ids, load, [(fade,), (cut,)], lambda: None, 4 * RATE + 44)
    assert path.stat().st_size <= 4 * RATE + 44

    def check():
        if path.exists() and path.stat().st_size > 44:
            raise CancelledError

    with pytest.raises(CancelledError):
        path = tmp_path / "cancelled.wav"
        write_mix(path, ids, load, [(fade,), (cut,)], check, 10**7)


@pytest.mark.parametrize("tail", [1, 257, 4409, 4410, 4411])
def test_splice_across_write_blocks_matches_single_fade(tail):
    from relay.audio.continuous import BLOCK, JOIN, _body

    samples = np.full((BLOCK + tail, 2), 0.2, dtype="float32")
    before = np.full((JOIN, 2), [-0.1, 0.3], dtype="float32")
    after = np.full((JOIN, 2), [0.4, -0.2], dtype="float32")
    blocks = []
    _body(samples, before, after, (1, 1), blocks.append, lambda: None)
    expected = samples.copy()
    expected[:JOIN] = np.linspace(before[0], samples[0], JOIN)
    expected[-JOIN:] = np.linspace(samples[-1], after[-1], JOIN)
    np.testing.assert_allclose(np.concatenate(blocks), expected, atol=1e-7)
