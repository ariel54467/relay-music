# Day 10 · December 20, 2026 · Comparing transitions

## Initial implementation report, before review

Added a fixed four-second native crossfade alongside the natural cut and
Smart mix. All three excerpts should use the same pair and match integrated
loudness. The selected comparison should persist when browsing the playlist.
Added draggable source-time controls alongside numeric cue edits, a native
blend length from 0.5 to 6 seconds and reset. The automatic mode should keep
its stretch and fallback checks. Changed the engine version, preview cache
and audio routes.

Implementation touches `audio/mix.py`, `jobs.py`, `main.py`, the web transport,
cue editor, settings and styles, plus API, DSP, frontend and browser tests.
Pending checks include fixed boundaries, level and peak measurements, safe
timing, cache separation, disk reservation, cue dragging, reset, order
independence, responsive layout, regression tests and diff review.

## Review and results

Reviewed the diff, UI captures and the measured PCM. The first run passed
136 Python tests and all 10 Edge workflows. Review identified a case where
the fixed reference could contain only silence on one side after a valid
manual edit. Extended the reference through long quiet regions and added
a test for 16 seconds of silence on both sides. Clarified slider labels
and checked that the native blend button is pressed before screenshot capture.

Final verification passed 137 Python tests, Ruff lint and formatting, 9
frontend tests, ESLint, TypeScript, Vite production build and 10 Edge
workflows. The three default demo excerpts measured −22.234 LUFS each.
Original, fixed and smart durations were 28.681, 24.000 and 20.426 seconds,
with peaks 0.8839, 0.8900 and 0.7764. All 16 expected hits remained in the
smart WAV with median absolute error 1.48 ms and maximum 5.48 ms.
Four-second reference timing and waveform correlation held through edits.
The browser tests dragged a cue, set a six-second custom fade, switched
between versions, changed playlist selection and restored default settings.

Day 10 is complete. The comparison is a mechanical check on generated audio.
There are no listener preference results. Launch with the
[README](../../README.md) instructions. Next, keep edits attached to their
playlist edges, recheck neighbors and support presets and custom settings.
