# Relay progress

**December 17, 2026 · Milestone 1, day 1 of 4 complete.** The [two-track studio](README.md) is runnable. [Daily report](docs/reports/day-01.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

- Generated Afterglow and Nightfall, decoded mono and stereo files, and rendered two playable previews. The demo's 16 drum attacks had 1.47 ms median absolute error in the four-bar overlap.
- Passed 14 Python tests, 2 frontend unit tests, both linters, TypeScript and production build, and 2 Edge tests covering playback, switching, replay, seek, refresh, WAV download and local pair import.
- A short unwarped fade is available for unreliable transitions. Only synthetic audio has been tested so far. No model is active.
- Installed and built a fresh clone from GitHub. Both Edge tests passed again. Use `feature/relay-studio` for ongoing work and `milestone/01` for the M1 checkpoint.

## Resume here

**Day 02 · December 18 at 19:00 Taipei.** Begin in `apps/api/relay/main.py`. Add tests for queued and in-flight cancellation and partial artifact cleanup, then implement cancellation, session deletion, disk bounds and per-file results. Expand decode tests with clipped, unusual-rate, malformed, short and silent files. Leave unrelated changes intact. Write the implementation report before reviewing, fixing and retesting.

Milestone 1 still needs cue search and overrides, ambiguity checks and the full acceptance run. Subsequent milestones cover ordering, studio controls and full export, preference learning, and evaluation.

## Launch

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) and click the lime **Play demo** button. Review [the test commands](README.md#development-and-checks) before the next push.
