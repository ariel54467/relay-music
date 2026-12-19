# Relay progress

**December 20, 2026 · Day 11 complete.** Playlist edits now check neighboring blends. Balanced, Gentle, Native fade and custom settings are available. [Daily report](docs/reports/day-11.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

Passed 141 Python tests, 10 frontend tests, 11 Edge workflows, Ruff, ESLint, TypeScript and production build. Checked cue conflicts, repeated occurrences, stale WAV links and reset. Only generated material was tested.

## Usage checkpoint · December 20, 2026

Stopped at 8% remaining in the five-hour window, 38% weekly. The five-hour
reset was reported for 05:37:37 Taipei time. Check usage again after reset
before resuming. Day 11 is reviewed and committed at `47c51c6`. No Day 12
code has been started. Commits remain local. Cleanup of the ignored test
directories was blocked. The generated WAVs in `.relay/verify07` occupy
about 1.12 GB, separate from the studio library.

## Resume here

**Day 12 · Milestone 3.** Start with a short deterministic three-source fixture and verify sample-accurate cue-sheet offsets against the mixed WAV. Implement bounded chunk rendering, range seeking, WAV and matching JSON export. Preserve the existing preview worker and disk limits.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000), choose **Five-track demo**, clear **Preserve order** and click **Optimize order**.
