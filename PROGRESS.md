# Relay progress

**December 18, 2026 · Day 03 complete.** The [studio](README.md) now searches four-bar phrases and offers manual cue and tempo controls. [Daily report](docs/reports/day-03.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

- Passed 51 Python tests, 3 frontend tests, 4 Edge workflows, both linters, TypeScript and production build. The generated mix retained all 16 attacks with 1.47 ms median error.
- Verified manual source edits and resets, half/double ambiguity handling, missing beats and preservation of the original boundaries. The test server uses port 18000. Restart older studio servers for the new controls.

## Resume here

**Day 04 · Milestone 1.** Start in `tests/dsp/test_demo.py`. Verify independent rendered timing and latency, stereo, loudness, boundaries and fallback. Recheck transport and import from a clean Windows checkout, then publish results and a listening checklist.

Only synthetic audio has been evaluated. No model is active. Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) and click the lime **Play demo** button. Review [the test commands](README.md#development-and-checks) before the next push.
