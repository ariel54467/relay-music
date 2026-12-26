# Adaptive audio checks

Relay checks a candidate after processing the individual stereo layers, applying the gain and EQ curves, mixing and matching preview loudness. It encodes the result as PCM16 in memory and reads it back for inspection. Rejected trials stay off disk. The legacy demo still uses its existing stretch guard and [M1 acceptance tests](M1.md).

## What changes in the audio

The [renderer](../apps/api/relay/audio/mix.py) works at 44.1 kHz. Matched transitions use 2, 4, 8 or 16 bars of 4/4. Each changing tempo uses linked-stereo Rubber Band processing and a two-second ramp outside the overlap. A track already at the target rate bypasses stretching.

| Technique | Processing over normalized time u from 0 to 1 |
| --- | --- |
| Three-band DJ mix | Treble enters early, midrange timing depends on harmony and sync, and the bass changes hands on a bar boundary when synchronized. See [design and validation](dj-mix.md). |
| Beat-matched crossfade | Align the beats and use cosine and sine gains over a quarter cycle. |
| Phrase-aligned crossfade | Use selected structural boundaries and ease the equal-power gains with u²(3 − 2u). |
| Bass swap | Crossfade at the shared tempo and hand low frequencies from one track to the other during the middle 20% of the overlap. The maximum cut is 12 dB below 150 Hz. |
| Frequency-aware EQ | Crossfade at the shared tempo and gradually exchange the low-frequency cuts across the entire overlap. The maximum cut is 5 dB below 300 Hz. |
| Native fade | Use the equal-power curve without changing either tempo. |
| Ambient blend | Apply complementary linear gains at the original tempos. |
| Clean cut | Join the two cues without overlap. Ramp down and up for 88 samples on each side to suppress clicks. |

Bass swap and frequency-aware EQ subtract a time-varying amount of the low-pass signal, using a second-order Butterworth filter applied forward and backward on each channel. The specified cut is the low-frequency limit. Attenuation decreases through the crossover. The displayed waveforms reflect the processed layers.

Within an adaptive job the original cut and fixed four-second crossfade use up to 14 seconds on each side of the natural boundary. Relay extends this context through long silent openings or endings when the workspace allows it. The adaptive excerpt includes the selected overlap plus surrounding audio. Their durations can differ. Each source gets at most 6 dB of boost. The three previews share headroom and are attenuated to the lowest integrated loudness among them.

## Validation and recovery

The numerical limits in [quality.py](../apps/api/relay/audio/quality.py) are experimental engineering checks. They run independently of ranking. The worker tries the selected plan and up to two more ranked plans. If needed, it also tries an eligible native fade and clean cut when those techniques have not yet been tried. The upper bound is five attempts. Playlist retries must fit the neighboring plans. Failed attempts and their reasons appear in `result.quality.attempts`. The actual successful candidate appears in `result.plan`. If every attempt fails, the job reports an error.

| Check | Evidence and limits |
| --- | --- |
| Stretch | Reject changes above 5% per track, invalid channels, nonfinite output and incorrect lengths. The planner also enforces the user's tighter limit. |
| Rhythm | Compare transient attacks in the final PCM and the two processed layers against the tempo grid. Detect rises in the peak first difference with roughly 4 ms resolution. Require at least 62.5% usable attacks per signal and 50% common layer attacks. Reject a median error above 35 ms, median layer skew above 40 ms or a shift above 45 ms between the first and last groups of attacks. Reject more than 37.5% missing or over 60 ms late or early. |
| Level and continuity | Reject sample peaks at or above 0.9999, gaps longer than 550 ms below −80 dBFS, or a jump above 24 dB in sliding 400 ms RMS measured every 50 ms. At overlap edges check for a sample jump above 0.25 and four times the nearby 99.5th percentile. A strong existing drum attack can have a large sample jump. |
| Bass and spectral overlap | Inspect up to 96 Hann windows of 200 ms on the post-fader layers. Check for dominant 30–150 Hz peaks separated by 10–25 Hz with substantial power in both layers. Reject collisions in more than a quarter of windows when at least four are available. Shared spectral power is a masking risk indicator. Audible masking requires listening evidence. |
| Stereo and pitch | Compare each source overlap to its processed version. Reject shifts over 0.2 in the left-channel or side-energy fraction, or over 30 cents for a strong isolated, stable tonal peak. Complex or changing spectra often have no reliable pitch measurement. These checks cannot establish perfect channel phase or pitch preservation for arbitrary songs. |

The measurements appear in `result.quality.metrics`. Unavailable or inapplicable measurements are null. There is no validated vocal detector for mixed PCM. The planner can reject conflicting high-confidence input annotations. No vocal or emotion labels are inferred from the sound of a generated fixture.

## Reproduce the generated-pair comparison

From the repository root in PowerShell, with the installed virtual environment, run

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_adaptive.py
.\.venv\Scripts\python.exe -m pytest -q tests/dsp/test_techniques.py tests/dsp/test_demo.py
```

The [benchmark](../scripts/benchmark_adaptive.py) synthesizes Afterglow and Nightfall, analyzes both once and renders two sets of three WAVs in an isolated temporary folder under `.relay`. It reads the final PCM before cleanup. The original and fixed rows below come from the adaptive set. The separate percussion probe follows the M1 fixture test with a 44-sample hop, detects attacks in the final WAV and compares them with the known 121 BPM midpoint. Matches must be within 60 ms. Native clips have no shared beat target.

| Preview | Duration (s) | Overlap (s) | LUFS | Sample peak | Median / max error (ms) | Missed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original cut | 28.0000 | 0 | −22.325 | 0.88815 | — | — |
| Fixed fade | 24.0000 | 4 | −22.325 | 0.88074 | — | — |
| Legacy four bars | 20.4263 | 7.9338 | −22.234 | 0.81192 | 1.476 / 5.484 | 0 of 16 |
| Adaptive eight-bar DJ mix | 28.3678 | 15.8679 | −22.325 | 0.74466 | 0.798 / 8.174 | 0 of 32 |

One Windows run with Rubber Band and engine `relay-0.8.0` took 7.060 seconds for analysis. Planning and rendering all three previews took 1.374 seconds in legacy mode and 2.529 seconds in adaptive mode. The first adaptive candidate passed. Timings exclude synthesis, decoding, API work and optional A/B preparation. They vary by machine and cache state.

The [Day 13 review](reports/day-13.md#review-and-fixes) compares matched four-bar preview and export excerpts, including the joins outside the tempo ramps.

The two overlaps cover different passages and beat counts. This single synthetic example cannot establish a listening preference, estimate a population fallback rate or validate a learned model. No listener ratings or real recordings were used.
