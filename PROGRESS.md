# Relay progress

**December 18, 2026 · Milestone 1, day 2 of 4 complete.** The [two-track studio](README.md) supports cancellable local imports and session deletion. [Daily report](docs/reports/day-02.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

- Added per-file progress, warnings and errors, queue and disk limits, cancellation, and a **Sessions** window for local cleanup. Restart recovery preserves completed sessions. Running jobs stop between processing steps.
- Passed 41 Python tests, 2 frontend unit tests, both linters, TypeScript, production build and 3 Edge tests. Covered partial writes, storage failures, legacy records, resampling, cancellation, retry, deletion and playback. Edge uses isolated test audio and needs port 8000 free.
- The four-bar demo still measured 1.47 ms median absolute error across 16 drum attacks with no misses. Only synthetic audio has been tested. No model is active.
- Use `feature/relay-studio` for ongoing work and `milestone/01` for the M1 checkpoint. The [Day 01 report](docs/reports/day-01.md) records the first clean install.

## Resume here

**Day 03 · December 19 at 19:00 Taipei.** Start in `tests/dsp` with missing beats, pickups, half/double tempo and unsafe stretch cases. Refine intro/outro confidence in `apps/api/relay/audio/analysis.py`. Search cue alternatives in the boundary windows, preserve musical material by default, and expose cue overrides and tempo tolerance. Keep cancellation and preview limits intact. Write the initial report before review, fixes and retesting.

Milestone 1 still needs cue search and overrides, ambiguity checks and the full acceptance run. Subsequent milestones cover ordering, studio controls and full export, preference learning, and evaluation.

## Launch

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) and click the lime **Play demo** button. Review [the test commands](README.md#development-and-checks) before the next push.
