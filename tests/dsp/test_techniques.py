"""Synthetic layer and delivered PCM checks. No listening preference labels."""

from concurrent.futures import CancelledError
from dataclasses import replace

import numpy as np
import pytest
import soundfile as sf
from relay.audio import RATE, quality
from relay.audio.analysis import Analysis, Section
from relay.audio.mix import Transition, render, render_variant
from relay.planning.adaptive import ENVELOPES, FILTERS, METHODS
from relay.planning.score import Score
from relay.planning.settings import SYNC


def candidate(technique, bars=2):
    synced = technique in SYNC
    seconds = 0 if technique == "cut" else 2 * bars
    return Transition(
        METHODS[technique],
        "Generated test signal",
        seconds,
        120 if synced else None,
        40 - seconds,
        0,
        40,
        0,
        0,
        Score(0, {}, 0, 1),
        technique=technique,
        bars=bars if synced else None,
        candidate_id=technique,
        incoming_end=seconds,
        gain_envelope=ENVELOPES.get(technique, "equal-power"),
        eq=FILTERS.get(technique, {}),
    )


@pytest.fixture(scope="module")
def tracks():
    t = np.arange(RATE // 2) / RATE
    drum = np.random.default_rng(9).normal(0, 0.2, t.shape) * np.exp(-450 * t)

    def signal(hz):
        bass = 0.1 * np.sin(2 * np.pi * hz * t)
        tone = np.sin(2 * np.pi * hz * 5 * t)
        beat = np.stack([bass + 0.04 * tone + drum, bass - 0.03 * tone + drum], axis=1)
        return np.tile(beat.astype("float32"), (80, 1))

    beats = np.arange(80) / 2
    s = Section(120, beats.tolist(), beats[::4].tolist(), 1, 1, 1)
    analysis = Analysis(s, s, 0, 40)
    return signal(56), signal(94), analysis, analysis


def test_synchronized_gain_accounts_for_peaks_outside_preview(tracks):
    a, b, aa, bb = tracks
    a, b = a.copy(), b.copy()
    a[0, 0], b[-1, 1] = 1, -1
    _, metadata = render_variant(a, b, aa, bb, candidate("beat"))
    assert metadata["source_gains"] == pytest.approx([0.89, 0.89])


@pytest.mark.parametrize("bars", [2, 4, 8, 16])
def test_duration_and_pcm_validation_without_stretcher(tracks, tmp_path, bars, monkeypatch):
    monkeypatch.setattr("relay.audio.mix.stretch", lambda *args: pytest.fail("Unnecessary stretch"))
    p = candidate("beat", bars)
    result = render(*tracks, tmp_path, planned=p, max_bytes=32 * 1024**2)
    mix, rate = sf.read(tmp_path / "smart.wav", dtype="float32")
    assert mix.shape == (round((bars * 2 + 12.5) * RATE), 2)
    assert result["smart"]["overlap"] == bars * 2
    assert result["plan"]["technique"] == "beat"
    assert not result["quality"]["attempts"]
    assert rate == RATE
    metrics = result["quality"]["metrics"]
    assert np.max(abs(mix)) == metrics["peak"] < 0.9
    assert metrics["beat_median_ms"] < 5
    assert metrics["missed_beats_max"] == 0
    assert metrics["vocal_conflict"] is None
    assert 0 < metrics["spectral_overlap"] < 1
    assert sum(f.stat().st_size for f in tmp_path.iterdir()) < 32 * 1024**2


def test_every_technique_changes_the_mix(tracks):
    regions = {}
    for method in METHODS:
        audio, data = render_variant(*tracks, candidate(method))
        i = round(data["start"] * RATE)
        if method == "cut":
            assert data["overlap"] == 0
            assert np.max(abs(audio[i - 1 : i + 1])) < 1e-6
            continue
        span = audio[i : i + 4 * RATE]
        regions[method] = span / np.linalg.norm(span)
    # Same-tempo beat matching and a native fade use the same gain law.
    for method, reference in (
        ("bass", "beat"),
        ("eq", "beat"),
        ("bass", "eq"),
        ("phrase", "beat"),
        ("ambient", "native"),
    ):
        assert np.linalg.norm(regions[method] - regions[reference]) > 0.05


def test_three_band_identical_sources_do_not_swell(tracks):
    from relay.audio.mix import _blend

    source = tracks[0][: 4 * RATE].copy()
    a, b = source.copy(), source.copy()
    assert _blend(a, b, candidate("dj")) == 2
    np.testing.assert_allclose(a + b, source, atol=2e-6)


def test_post_mix_level_uses_both_channels_and_checks_beyond_the_overlap():
    audio = np.zeros((4 * RATE, 2), dtype=np.float32)
    audio[: 2 * RATE, 0] = 0.2
    audio[2 * RATE :, 1] = 0.1
    assert quality._post_mix_level(audio, 2 * RATE) == pytest.approx(-6.0206, abs=0.001)
    audio[2 * RATE :] = 0.001
    with pytest.raises(ValueError, match="24 dB"):
        quality._post_mix_level(audio, 2 * RATE)


def test_three_band_lands_bass_on_change_and_ignores_small_fluctuations():
    from relay.audio.dj import _handoff

    a = np.ones((800, 2), dtype="float32")
    b = a.copy()
    b[:300] *= 0.9
    assert _handoff(a, b, 8) == 0.5
    b[:300] *= 0.1
    assert _handoff(a, b, 8) == 3 / 8
    assert _handoff(a, b, None) == 0.5


def test_shifted_beats_retry_native_without_mislabelling(tracks, tmp_path):
    a, b, aa, bb = tracks
    result = render(
        a,
        np.roll(b, RATE // 10, axis=0),
        aa,
        bb,
        tmp_path,
        planned=candidate("beat"),
        alternatives=(candidate("native"), candidate("cut")),
    )
    assert result["plan"]["technique"] == "native"
    assert result["plan"]["tempo"] is None
    assert "misaligned" in result["plan"]["fallback_reason"]
    assert result["quality"]["attempts"][0]["candidate_id"] == "beat"
    assert result["quality"]["metrics"]["beat_median_ms"] is None


def test_attempt_limit_and_cut_after_failed_processing(tracks, tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("test-only missing backend")

    monkeypatch.setattr("relay.audio.mix.stretch", fail)
    p = replace(candidate("beat"), rate_a=1.01, exit=35.96)
    result = render(
        *tracks,
        tmp_path,
        planned=p,
        alternatives=(
            *(replace(p, candidate_id=f"trial-{i}") for i in range(12)),
            replace(candidate("native"), rate_a=1.2),
            candidate("cut"),
        ),
    )
    assert result["plan"]["technique"] == "cut"
    assert result["smart"]["overlap"] == 0
    attempts = result["quality"]["attempts"]
    assert [t["candidate_id"] for t in attempts] == ["beat", "trial-0", "trial-1", "native"]
    assert "Stretch processing failed" in attempts[0]["reason"]
    assert "stretch limit" in attempts[-1]["reason"]


def test_cancel_or_exhaustion_never_publishes_trials(tracks, tmp_path):
    def cancel():
        raise CancelledError

    with pytest.raises(CancelledError):
        render(*tracks, tmp_path, planned=candidate("beat"), checkpoint=cancel)
    with pytest.raises(ValueError, match="workspace"):
        render(*tracks, tmp_path, planned=candidate("beat"), max_bytes=100)
    with pytest.raises(ValueError, match="No transition passed validation"):
        render(*tracks, tmp_path, planned=replace(candidate("beat"), rate_a=1.1))
    assert not list(tmp_path.iterdir())


def test_missing_target_cannot_report_a_synchronized_method(tracks):
    with pytest.raises(ValueError, match="Technique and tempo"):
        render_variant(*tracks, replace(candidate("beat"), tempo=None))


def test_manual_edits_beyond_silent_reference_edges(tracks, tmp_path):
    a, b, aa, bb = tracks
    tail, head = a.copy(), b.copy()
    tail[24 * RATE :] = 0
    head[: 16 * RATE] = 0
    p = replace(candidate("native"), exit=20, end=24, entry=16, incoming_end=20)
    result = render(
        tail,
        head,
        replace(aa, end=24),
        replace(bb, start=16),
        tmp_path,
        planned=p,
    )
    assert result["original"]["duration"] == 40
    assert result["fixed"]["duration"] == 36
    assert result["quality"]["metrics"]["silence_seconds"] == 0


def tone(hz):
    t = np.arange(4 * RATE) / RATE
    return np.column_stack([0.2 * np.sin(2 * np.pi * hz * t)] * 2).astype("float32")


def test_artifacts_detected_in_measured_audio():
    y = tone(440)
    before = y.copy()
    seam = 2 * RATE
    for error, broken in (
        ("Clipped", y * 6),
        ("silent gap", np.zeros_like(y)),
        ("Discontinuity", np.concatenate([y[:seam], y[seam:] + 0.5])),
        ("Abrupt level", np.concatenate([y[:seam] / 100, y[seam:]])),
    ):
        with pytest.raises(ValueError, match=error):
            quality.measure(broken, seam, candidate("cut"), ())
    with pytest.raises(ValueError, match="bass tones"):
        quality.measure(
            np.tile(y, (2, 1)),
            seam,
            candidate("native"),
            [(low, low, low) for low in (tone(60), tone(80))],
        )
    for error, after in (
        ("tonal peak", tone(450)),
        ("channel balance", y * np.array([1, 0], dtype="float32")),
    ):
        with pytest.raises(ValueError, match=error):
            quality.measure(
                np.tile(y, (2, 1)),
                seam,
                candidate("native"),
                [(before, after, after), (before, before, before)],
            )


def test_drift_and_missing_attack_evidence(tracks):
    left = tracks[0][: 4 * RATE]
    late = np.concatenate(
        [np.roll(beat, i * 420, axis=0) for i, beat in enumerate(np.split(left, 8))]
    )
    with pytest.raises(ValueError, match="drifting"):
        quality._rhythm(left, (left, late), 8)
    with pytest.raises(ValueError, match="Too few"):
        quality._rhythm(left, (left, tone(440)), 8)


@pytest.mark.parametrize("method", ["bass", "eq"])
def test_low_frequency_handoff_preserves_treble_and_splice_endpoints(method):
    from relay.audio.mix import _blend

    # Separate lows and highs by channel to measure each against the unfiltered fade.
    source = np.column_stack((tone(50)[:, 0], tone(2000)[:, 0]))
    a, b, left, right = (source.copy() for _ in range(4))
    _blend(a, b, candidate(method))
    _blend(left, right, candidate("beat"))
    np.testing.assert_allclose(a[0] + b[0], source[0], atol=1e-6)
    np.testing.assert_allclose(a[-1] + b[-1], source[-1], atol=1e-6)
    for layer, reference in ((a, left), (b[::-1], right[::-1])):
        ratios = []
        for center in (1, 2, 3):
            window = slice(center * RATE - RATE // 20, center * RATE + RATE // 20)
            gain = np.linalg.norm(layer[window], axis=0) / np.linalg.norm(reference[window], axis=0)
            assert gain[1] == pytest.approx(1, abs=0.002)
            ratios.append(gain[0])
        early, middle, late = ratios
        assert early > middle > late
        if method == "bass":
            assert early > 0.99 and late < 0.28
        else:
            assert 0.9 < early < 0.96 and 0.6 < late < 0.67
