# Relay progress

**December 26, 2026 — Code review and regression verification.** The current
adaptive studio and Auto DJ engine were reviewed. Stale plans now require
replanning, current engine sessions remain readable, and HTTP errors surface
clear messages. 196 Python tests, 15 frontend tests, 18 Edge workflows,
lint, formatting, TypeScript, production build and Windows launcher smoke
test passed. See the [review report](docs/reports/review-2026-12-26.md).
Listening tests on authorized recordings remain open.

**December 23, 2026 · Auto DJ machine learning.** Engine 0.10.0 uses
[a local section classifier](docs/section-model.md) trained on generated
arrangements. Preference learning remains inactive. The next evaluation
should use independent, labeled arrangements and compare listener judgments.

**December 23, 2026 · Auto DJ cue comparison.** Engine 0.9.1 [compares up
to three exits](docs/dj-mix.md#choosing-between-exits-in-091) against the
next song. The five generated tracks produced a 137.31-second WAV with
two eight-bar mixes and two six-second native-tempo blends. All four
passed validation on the first attempt. Human preference remains untested.

**December 23, 2026 · Auto DJ.** Engine 0.9.0 adds [optional early exits](docs/dj-mix.md#auto-dj-short-edits).
Four early exits produced a 130.09-second five-track demo. On a generated
192-second source, preview and export used the same 136.01-second exit
and matched across the 15.87-second overlap. All 186 Python tests, 13 web
tests and four targeted Edge workflows passed.

**December 23, 2026 · Three-band DJ mix.** [Engine 0.8.0](docs/dj-mix.md) adds independent treble, midrange and bass curves, bar-aware bass changes and gain correction to automatic previews and the Adaptive DJ technique. A five-track generated WAV passed all four transitions on the first attempt. Listening evaluation remains open.

**December 23, 2026 · Smart mix update.** Engine `relay-0.7.2` adds a staged bass handoff to automatic Balanced and Gentle previews. When synchronization is unavailable, eligible pairs use six seconds of native-tempo EQ blending. Previously rendered previews retain their original audio. Replan existing playlists to apply the change.

**December 23, 2026 · Day 13 in progress.** Engine `relay-0.7.1` aligns synchronized preview joins and source peak limits with continuous export. The [fixture review](docs/reports/day-13.md#review-and-fixes) includes measurements and instructions for regenerating paired WAVs.

**December 22, 2026 · Day 13 in progress.** The mobile player keeps volume and mute visible. Keyboard tests cover volume restoration and focus return. The [Day 13 report](docs/reports/day-13.md) includes synthetic bass, EQ and splice checks and a 200-entry planning benchmark. Adaptive optimization took 23.519 seconds with a peak working set of 112.8 MiB on generated beat grids without spectral features.

**December 21, 2026 · Day 12 complete.** Adaptive planning, render validation, blind comparisons and continuous WAV/JSON export are available on `feature/relay-studio`. Balanced still opens first. [Daily report](docs/reports/day-12.md) · [20-day plan](docs/ROADMAP.md)

## Day 12 verification

Passed 172 Python tests, 13 frontend tests, 15 Edge workflows, Ruff checks and formatting, ESLint, TypeScript and a production build. The optimized five-track demo WAV and cue sheet agree at 8,471,696 stereo frames at 44.1 kHz. See [render validation](docs/render-validation.md) for the generated-pair comparison.

Only generated material was tested. Vocal annotations can inform a plan, but automated vocal and emotion detection remain unverified. No listener study has been run. Machine learning remains inactive.

## Historical checkpoint · December 20, 2026

[Day 11](docs/reports/day-11.md) was reviewed and committed locally at
`47c51c6` with 141 Python tests, 10 frontend tests and 11 Edge workflows
passing. The previous session stopped at 8% remaining in the five-hour
window and 38% weekly. At that checkpoint cleanup of ignored test directories
was blocked. Generated WAVs in `.relay/verify07` occupied about 1.12 GB,
separate from the studio library.

## Resume here

Auto DJ 0.11 uses [sections-2](docs/section-model.md), trained on 220
generated tracks. The independent detected-grid audit placed 17 of
24 changes in the shortlist. The five-track cue sheet includes post-mix
stereo levels. The audit measures cue location only. Listening quality
and performance on user recordings remain unverified.

**Day 13 · Milestone 3.** Use only Relay’s generated fixtures for now. Review the paired excerpts for audible bass, EQ and splice issues. Add a generated example with known phrase boundaries to check phrase selection. Keep automated vocal and emotion estimates unavailable pending validation. Keep next-song trials separate from same-pair comparisons.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe .\scripts\serve.py
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records local test workarounds. Open the URL printed by the launcher and click **Try adaptive** below the waveform. For full export, choose **Five-track demo**, set **Playlist blend** to **Adaptive** and click **Optimize order**. All transitions must use Adaptive for full export.
