# Relay progress

**December 20, 2026 · Day 10 complete.** Original cut, Fixed fade and Smart mix share one playlist order. Drag source cues or choose a native fade. [Daily report](docs/reports/day-10.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

137 Python tests, 9 frontend tests and 10 Edge workflows passed with lint and production build. All three default WAVs measured −22.234 LUFS. Smart mix retained all 16 expected hits with 1.48 ms median absolute timing error. No listening evaluation was performed.

## Resume here

**Day 11 · Milestone 3.** Replan edited playlist transitions, verify neighboring overlap and invalidate stale exports. Add tested mix presets and custom settings.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000), choose **Five-track demo**, clear **Preserve order** and click **Optimize order**.
