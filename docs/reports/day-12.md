# Day 12 · Adaptive transitions and continuous export

## Initial implementation report before final review

The work resumes from Day 11 on `feature/relay-studio`. The author approved
the pasted upgrade brief as the specification. The original project prompt
and earlier reports remain the reference for legacy behavior.

The previous planner assessed a single four-bar duration and a shared midpoint
before the playlist could evaluate the impact on the next transition. Section
averages could conceal local changes, and the 30-second window could not cover
16 bars at 120 BPM. A failed stretch could only fall back to one native fade.

The new optional Adaptive path spans `audio/analysis.py`, `features.py`,
`local.py`, the cue search, `planning/adaptive*.py`, `settings.py`,
`neighbors.py` and the playlist solver. It aims to compare protected cue
windows, tempo targets, processing choices and neighboring blends before
selecting a playlist. The legacy engine and measurements remain available.

The renderer, PCM checks and offline worker should retain validated alternatives
and make retry reasons visible. The studio adds technique and duration controls,
overlap evidence, anonymous comparisons and full mix controls. The local API
and SQLite jobs now include comparison and export paths. The continuous
renderer should stream bounded chunks, incorporating the selected ramps and
saving the actual frame positions for each occurrence in a JSON cue sheet.

Pending final review covers cue-sheet readback, session cleanup, disk accounting,
browser switching and seeking, benchmark reproduction, missing evidence and all
regression checks. Automated playback and synthetic measurements cannot establish
listener preferences. No model is active.

## Review and fixes · December 21, 2026

- A first pass selected long ambient blends on dense percussion. Automatic ambient selection now requires fewer than one detected attack per second and at least 60% signal coverage on both sides. The manual option stays available.
- Rendering a replacement candidate could consume space reserved for the next transition. Planning and retries now reserve the neighboring ramps and at least 50 ms of unblended middle audio. If the proposed order has no feasible combination, Relay retains the feasible baseline.
- Export metadata could lose occurrence offsets when the worker added names. Separate fields now preserve the actual source ranges and display names. Tests check repeated occurrences, changed source files and sample positions against decoded PCM.
- The editor reports severe conflict reasons. Blind trial records retain source hashes and partition information. A tie, skip, personal judgment and transition preference have distinct meanings. Next-song preferences require separate trials.

## Final verification

The Windows run passed 172 Python tests, 13 frontend tests and 15 Edge workflows. Ruff lint and format checks, ESLint, TypeScript and the production build passed. Playwright used one worker and an isolated data directory with the installed virtual environment. Vite and Vitest used the runner config loader. The browser suite passed again after the final fixes.

Verification included three-source sample offsets, neighbor conflicts, fallback attempts, cancellation, stale export links, seeking and deletion. Corresponding synchronized preview and full-mix PCM had correlation above 0.9999 in the generated test. The exported five-track order was Low Tide → Afterglow → Nightfall → Streetlights → Overpass.

| Outgoing track | Incoming track | Rendered transition |
| --- | --- | --- |
| Low Tide | Afterglow | 0.5 s native fade |
| Afterglow | Nightfall | 8-bar bass swap |
| Nightfall | Streetlights | 0.5 s native fade |
| Streetlights | Overpass | 16-bar bass swap |

All four plans passed on the first attempt. The stereo 16-bit WAV and JSON both reported 8,471,696 frames at 44,100 Hz (192.102 seconds). The absolute sample peak was 0.88998. The order score changed from 58.05 to 142.77 out of 400 under the experimental weights. These numbers describe the planner's objective only.

## Reproduce the comparison

Run the following from the repository root with the installed environment.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/benchmark_adaptive.py
```

With Rubber Band available, the final generated-pair run took 6.765 s to analyze both sources. Planning and rendering three previews took 1.416 s for legacy and 2.437 s for Adaptive, excluding API and optional blind comparison work. The legacy overlap matched 16 of 16 expected attacks with median error 1.476 ms and maximum 5.484 ms. The adaptive overlap matched 32 of 32 with median error 0.835 ms and maximum 8.174 ms. These measurements cover different passages. See [render validation](../render-validation.md) for original cut, fixed fade and both synchronized renders.

In the [studio](../../README.md), select **Five-track demo**, choose **Adaptive** under **Playlist blend**, clear **Preserve order** and select **Optimize order**. Render the full mix and download both files from the same job.

## Open evaluation

Testing used generated audio and synthetic annotations. There are no human listening results, validated vocal or emotion estimates, or trained models. Day 13 covers accessibility, large playlists and splice checks on authorized recordings. Future listening studies must assess transition quality and next-song choice separately.
