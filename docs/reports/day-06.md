# Day 06 · December 20, 2026 · Section analysis and directed cue scores

## Initial implementation report, before review

Started with a clean working tree on `feature/relay-studio`. Day 05 was complete. There was no checkpoint or partial Day 06 report.

The intended behavior is to measure each intro and outro, withhold weak key estimates, compare the outgoing outro with the incoming intro and score candidate four-bar overlaps before choosing an eligible pair. The existing boundaries, overrides, tempo limits and fallback should remain in force. A native fade should report its own score. The cue editor should show section keys and the last rendered mix's heuristic score with missing evidence identified. No automatic sequencing or learning is included.

Implementation files are `apps/api/relay/audio/{analysis,features,cues,mix}.py`, `apps/api/relay/planning/{__init__,score}.py`, `apps/web/src/{audio.ts,CueEditor.tsx,style.css}`, `apps/web/e2e/demo.spec.ts`, `tests/dsp/{test_features,test_demo}.py`, `tests/planning/test_score.py`, `tests/api/test_import.py`, `README.md` and [the scoring notes](../scoring.md). The analysis and engine versions changed to avoid reusing stale results. No dependency changes.

All new claims are pending review and verification. Check tonal accuracy and abstention, normalization, direction, candidate selection, missing evidence, edit penalties and the safety boundary. Inspect the diff and new files, run Python and web checks, fix findings and rerun. Use the installed virtual environment because the WinGet uv launcher did not run in this shell.

## Review and first retest

Reviewed the tracked diff and the new analysis, planning, documentation and test files. The first targeted run found four steady triads being assigned tempos and a divide by zero when scoring a candidate with missing tempo. Windows denied access to the default pytest temp directory, causing 27 setup errors. The default Vite config bundler also failed while reading an ancestor directory. Ruff flagged the note list, repeated default constructors and formatting.

Added a minimum onset strength for density and rhythmic evidence. Candidates now carry their incoming duration so energy comparison does not need a usable BPM. Rounded overrides are rescored at the exact times kept. Shared the immutable weight defaults and formatted the touched Python files. Moved test data to an ignored workspace directory and used the installed Vite runner config loader.

The first complete retest passed 81 Python tests, 7 web unit tests, ESLint, TypeScript, Vite production build, Ruff lint and formatting, and 6 Edge workflows. The editor screenshot showed the score and both key estimates. The temporary Playwright server needed an explicit stop after its last test. All 20 directed pairs among the five generated sketches produced finite results. Some estimates favored the relative major over the intended minor. Follow-up review covers uncertainty labels and incomplete overlap evidence.

## Final measurements

The editor now marks accepted keys below 0.40 confidence as tentative. An unknown key excludes harmony. A manual fade that extends beyond measured RMS frames loses the energy component. Missing MFCCs exclude timbre. Added regression tests for partial fades, beat support and sustained conflict.

| Generated material | Observed result |
| --- | --- |
| Afterglow outro → Nightfall intro | A minor (0.821) → E minor (0.300, tentative). Heuristic score 75.442/100, full evidence coverage, no skipped music. |
| Component values | Tempo 0.761, harmony 0.800, energy 0.921, phrase alignment 0.477, timbre 0.924. |
| Nightfall outro → Afterglow intro | 73.933/100. The reversed pair uses different sections. |
| Five demo tracks, all 20 directed pairs between distinct tracks | All scores finite and serializable, 19.284–75.442. Four beat-matched plans and 16 short fades at default settings. This check planned each pair independently. |
| Default generated WAVs | Original 28.681 s, peak 0.8900. Smart 20.426 s, peak 0.7817. Both measured −22.175 LUFS. All 16 hits detected, median absolute error 1.48 ms and maximum 5.48 ms. |

The four sustained major and minor test chords produced the expected keys and no tempo. Noise, a single note, an open fifth and silence gave no key. For Overpass, the estimator abstained on the intro and favored A major on the outro over F♯ minor. Both Streetlights sections favored D major over B minor. These relative-major estimates are tentative. Trial changes to peak weighting and temporal smoothing did not consistently resolve the ambiguity, so the original estimator remains. The [scoring notes](../scoring.md) document normalization and confidence.

## Final verification and launch

Passed 83 Python tests, Ruff lint and format checks, 7 Vitest tests, ESLint, TypeScript, Vite production build and all 6 Playwright workflows in Microsoft Edge. The editor test checked both key labels, the expanded components, the native fade's unknown phrase alignment and the narrow layout. Reviewed the expanded score screenshot. Used Python 3.12.16, Ruff 0.17.7 and Node 22.23.1 with the installed dependencies. The local test commands were

```powershell
$scratch = Join-Path (Get-Location) '.relay\verify06'
[void](New-Item -ItemType Directory -Path $scratch -Force)
$env:TEMP = $scratch
$env:TMP = $scratch
$env:OPENBLAS_NUM_THREADS = '1'
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q -s --tb=short
.\.venv\Scripts\ruff.exe check apps/api tests
.\.venv\Scripts\ruff.exe format --check apps/api tests
Push-Location apps/web
.\node_modules\.bin\vitest.cmd run src --configLoader runner
npm.cmd run lint
npm.cmd run check
.\node_modules\.bin\vite.cmd build --configLoader runner --emptyOutDir=false
Pop-Location
```

For Edge, the packaged `uv` executable could not run in this shell. Used a temporary copy of the Playwright config with the installed virtual environment's `python.exe -m uvicorn`, adjusted relative paths and an isolated test library. Ran the installed Playwright CLI with one worker on loopback port 18000. Stopped only that test server after all six tests finished. No project runner or dependency settings changed. The standard [development commands](../../README.md#development-and-checks) remain available on a normal installation.

From the repository root with the installed environment and production build, launch with

```powershell
.\.venv\Scripts\python.exe -m uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

For normal Windows setup with working uv, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. Open [Relay](http://127.0.0.1:8000) and click **Play demo** first. Open **Edit cues** → **Heuristic score**. Compare **Original cut** and **Smart mix**, listen for a steady pulse across the overlap, then set the tempo limit to 0% and check the shorter unwarped fade. See the [listening checklist](../M1.md).

## Limits and next action

Only generated material was tested. Browser playback was verified mechanically. No listening audition, real-music evaluation or listener preference study was performed today. Scores compare one pair under the documented heuristics. No playlist optimization or learning is active.

Day 06 is complete. Next session, start Day 07 with a brute-force reference for small directed paths over occurrence IDs. Compare subset dynamic programming and deterministic multi-start search with the original-order baseline. No Day 07 code was started.
