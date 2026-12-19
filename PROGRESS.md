# Relay progress

**December 20, 2026 · Day 07 complete.** Directed playlist sequencing is available in Python. [Daily report](docs/reports/day-07.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

Passed 127 Python tests and Ruff checks. Both solvers matched exhaustive enumeration on the five generated sketches, raising the heuristic total from 99.919 to 218.195 out of 400. The exact solver matched all 42 small directed test cases. No listening evaluation was performed. Automatic ordering is not yet connected to the studio.

## Resume here

**Day 08 · Milestone 2.** Connect the ordering solver to versioned analysis, plan and render APIs and SQLite caching. Enforce locks and validate that adjacent transitions fit on each middle track. Check the order and previews in Edge.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records the local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000) and click **Play demo**, then **Edit cues** → **Heuristic score**.
