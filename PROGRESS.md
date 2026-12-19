# Relay progress

**December 20, 2026 · Day 08 complete.** Milestone 2 is complete. Score and optimize playlists, then preview planned transitions. [Daily report](docs/reports/day-08.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

135 Python tests, 7 frontend tests, 7 Edge workflows, Ruff, ESLint, TypeScript and production build passed. The generated demo scored 99.9/400 initially, 218.2 after optimization and 197.0 with the first track locked. These are heuristic totals. No listener study was performed.

## Resume here

**Day 09 · Milestone 3.** Make the playlist editor responsive, show per-source import status, enable keyboard selection and keep playback controls available. Test changing transitions with repeated entries and at phone width.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000), choose **Five-track demo**, clear **Preserve order** and click **Optimize order**.
