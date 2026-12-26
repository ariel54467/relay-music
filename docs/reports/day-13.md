# Day 13 - Keyboard access and large playlists

## Initial implementation report before review

The transport in main.tsx and style.css should keep volume and mute available
on small screens, restore the last audible level and leave modified shortcuts
to the browser. Comparison.tsx and the transport announce slider values.
demo.spec.ts checks the keyboard route through the player and cue editor.

scripts/benchmark_playlist.py exercises build_plan on 200 generated beat
grids. Timing excludes analysis. Windows memory should include the interpreter
and imported libraries. test_techniques.py probes how each layer hands over
low frequencies while retaining treble. Browser layout, filter measurements
and benchmark results still need verification. No authorized music corpus
or labeled vocal detector evaluation has been identified.

## Review and measurements on December 22, 2026

Below 1051 CSS pixels the old layout hid the volume slider. At 570 pixels
and below it also hid mute. The player now uses two rows on phones. Muting
and unmuting restores the most recent positive slider value. A 320-pixel
Edge test checked Tab and Shift+Tab, volume changes, Space, Enter, Escape,
focus return and paused playback. The same test checks horizontal fit
and slider visibility at 360, 600 and 900 pixels. These checks do not cover
physical touch devices or a screen reader.

### Planning 200 entries

From the repository root run the following commands with the installed
environment. Each invocation starts a fresh Python process.

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_playlist.py
.\.venv\Scripts\python.exe scripts/benchmark_playlist.py --adaptive
.\.venv\Scripts\python.exe scripts/benchmark_playlist.py --optimize
.\.venv\Scripts\python.exe scripts/benchmark_playlist.py --adaptive --optimize
```

| Engine | Order | Wall time | Peak working set |
| --- | --- | ---: | ---: |
| Legacy | Preserved | 0.011 s | 104.7 MiB |
| Adaptive | Preserved | 0.041 s | 105.9 MiB |
| Legacy | Optimized | 7.327 s | 107.3 MiB |
| Adaptive | Optimized | 23.519 s | 112.8 MiB |

Each row is one Windows run with Rubber Band available. An initial external
measurement tracked the virtual environment launcher and was discarded.
The script now queries the running interpreter's process ID. Memory includes
imports and source grids. Time covers build_plan, including serialization to
dictionaries. All four plans returned 199 transitions and retained all IDs.
Optimization scores met or exceeded the preserved baseline in both engines.

Each source index has a synthetic 96-beat grid with tempo cycling from 112
through 152 BPM. Optimizing scores 39,800 directed pairs. The grids have no
local spectral features. Feature extraction, analysis cache reads, audio
rendering and browser time are excluded. Real playlist cost remains unknown.

### Audio checks

The new tests isolate a 50 Hz tone and a 2 kHz tone on separate channels.
Against the plain fade, both techniques preserve the higher tone within
0.2% in three windows. Bass swap retains over 99% of the outgoing low tone
at one quarter and under 28% at three quarters. EQ reduces it more gradually.
The incoming layer passes the same checks in reverse.

Five additional checks compare the streamed join against a continuous
linear fade, including a final block of just one frame and splits either
side of the 100 ms join. All matched within 0.0000001 sample amplitude.
The existing synthetic phrase fixture tests a spectral change. It cannot
establish that a selected boundary is musically appropriate.

## Regression results and remaining work

The first Edge run passed 15 of 16 workflows. Global scroll padding moved
the active transition out of view when pausing playback after closing the
phone playlist. Limiting the extra scroll margin to main editor controls
fixed the failure. Both targeted keyboard tests and all 16 Edge workflows
passed on rerun with one worker and an isolated library.

The Python suite passed 174 tests. The five splice cases added during that
run passed separately, covering all 179 collected tests. All 13 frontend
tests, TypeScript, ESLint, Ruff lint and formatting, and the production build
passed. The Windows run used the installed virtual environment for Uvicorn
and the runner config loader for Vite and Vitest.

Day 13 remains open for listening checks on authorized recordings. Compare
the same passages in the preview and exported WAV, including the entry and
exit ramps. Log audible discontinuities and phrase errors separately from
measurements. No vocal detector was validated, no emotion estimates were
enabled and no next-song or listener judgments were collected.

## December 23 implementation before review

The fixture-only review script renders Afterglow into Nightfall with each
eligible four-bar technique. It should align the delivered WAVs using their
own cue metadata, match level with one gain across both channels and measure
the overlap, tempo ramps and joins independently. Each run should leave
paired excerpts and a JSON report under .relay.

### Review and fixes

The first run showed that previews kept the time stretcher active beyond
both ramps while the export crossfaded back to native audio. Correcting
that alone left an entry discrepancy. Before the join, the beat preview
was 1.213 times the level of the aligned export after overlap matching.
The exported body respected an earlier source peak outside the preview.

Engine `relay-0.7.1` uses the native recording outside the ramps in
synchronized adaptive previews and applies the same 100 ms joins as a
two-track export. Both paths now limit each synchronized layer's gain
using the source peak up to the outgoing cue or from the incoming cue.
Longer playlists can still interpolate gains between different transitions
and shorten joins when the native interval is very short.

Run `.\.venv\Scripts\python.exe scripts/review_splices.py` from the project
root. Open the printed directory for stereo preview/export WAV pairs and
`report.json`. Each excerpt starts three seconds before the overlap.
The two-second ramps begin at 1.000 s and 10.934 s. Check the bass
handoff around 6.967 s and the return to native audio at 12.934 s.

The table shows RMS differences in PCM16 steps after fitting one stereo
gain over the overlap. Each join spans 100 ms. All three plans used the
same cues and a 7.934 s overlap.

| Technique | Initial entry | Initial exit | Final entry | Final exit | Final overlap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Beat | 154.0432 | 1257.4072 | 0.4089 | 0.4066 | 0.4029 |
| Bass swap | 160.4953 | 1310.0736 | 0 | 0 | 0 |
| EQ | 159.9475 | 1305.5823 | 0 | 0 | 0 |

Both ramps also matched exactly for bass and EQ. The beat export needed
a gain of 0.975117 to match the preview, which shares mastering with its
references. The beat ramp errors were 0.4042 and 0.4034 PCM16 steps.

The four-bar phrase option was ineligible. An additional planner check
found no phrase candidate at any supported length for Afterglow and
Nightfall or Overpass and Streetlights, in either direction. The structural
threshold was left unchanged. This run used generated fixtures exclusively.
The measurements establish waveform agreement for this pair. They cannot
establish musical quality or listener preference.

All 182 Python tests passed with one warning. New regression tests compare
both preview joins with the streamed body and check peaks outside the
preview. Ruff lint and format checks passed. The [updated eight-bar
benchmark](../render-validation.md#reproduce-the-generated-pair-comparison)
detected all 32 expected attacks with a median error of 0.835 ms.
