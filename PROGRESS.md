# Relay progress

**December 18, 2026 · Day 04 complete.** Milestone 1 passed its [automated acceptance checks](docs/M1.md). [Daily report](docs/reports/day-04.md) · [20-day plan](docs/ROADMAP.md)

## Verified today

- The fresh Windows build passed 61 Python tests, 3 frontend tests, 4 Edge tests, lint, format, type and build checks.
- Detected 16 of 16 drum attacks with 1.48 ms median and 5.48 ms maximum error. Independent stereo tests measured no skew on paired attacks. The native fade preserved source timing. Only synthetic audio was evaluated.

## Resume here

**Day 05 · Milestone 2.** Begin with playlist matching tests in the web app. Accept explicit local selections and M3U/M3U8, show ambiguous and missing matches, preserve repeated occurrences, expose locks and add an awkward generated playlist of 4–6 tracks.

Keep the two-song demo and the M1 checkpoint intact. Continue on `feature/relay-studio`. Write the initial implementation report before review, fixes and retesting.

## Launch

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [127.0.0.1:8000](http://127.0.0.1:8000) and click the lime **Play demo** button. Review [the test commands](README.md#development-and-checks) before the next push.
