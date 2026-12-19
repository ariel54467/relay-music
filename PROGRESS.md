# Relay progress

**December 20, 2026 · Day 09 complete.** The playlist now has a transition navigator, keyboard controls, source status and a shared player. [Daily report](docs/reports/day-09.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

Passed 9 web tests, 9 Edge workflows, ESLint, TypeScript and production build. Checked focus, resizing, repeated sources, the last transition of a 200-entry list and playback continuity. Day 08 passed 135 Python tests. No listening study was performed.

## Resume here

**Day 10 · Milestone 3.** Add a fixed crossfade and compare it with the original cut and smart mix independently of order. Add draggable cues and blend length controls. Test reorder, changes and reset.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000), choose **Five-track demo**, clear **Preserve order** and click **Optimize order**.
