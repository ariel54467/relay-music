# Relay progress

**December 20, 2026 · Day 06 complete.** The cue editor shows section keys, confidence and a [directed heuristic score](docs/scoring.md) for the rendered pair. [Daily report](docs/reports/day-06.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

Passed 83 Python tests, 7 frontend tests, 6 Edge workflows, Ruff checks, ESLint, TypeScript and the production build. All 20 directed pairs of distinct demo tracks produced finite scores. Afterglow → Nightfall scored 75.44/100. The final WAV retained all 16 hits at 1.48 ms median absolute error.

Only generated material was checked. Relative major and minor keys remain ambiguous on two sketches. No listening evaluation was performed. The studio still analyzes one selected pair at a time. Automatic sequencing and learning remain inactive.

## Resume here

**Day 07 · Milestone 2.** Start with a brute-force oracle in `tests/planning/test_sequence.py` for small directed paths with distinct occurrence IDs and no return edge. Implement subset DP up to the configurable cutoff, then deterministic multi-start greedy search and local improvement. Verify against exhaustive paths and the original-order baseline.

Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

With the installed environment and built web app, use

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. The [Day 06 report](docs/reports/day-06.md) records the local test workarounds. Open [127.0.0.1:8000](http://127.0.0.1:8000) and click **Play demo**, then **Edit cues** → **Heuristic score**.
