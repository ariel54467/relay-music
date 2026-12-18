# Day 04 · December 18, 2026 · Milestone 1 acceptance

## Initial implementation report, before review

Added `tests/dsp/test_acceptance.py` for independent impulses through the pitch-preserving stretch path, channel identity and skew, exact timestamps around a natural cut and fallback comparisons. Extended the Edge transport checks for keyboard controls and replay after the end. Added a PowerShell check command for a clean checkout. A separate checkout of the published Day 03 code is being used for installation testing.

Pending work includes inspecting the changes, measuring actual timing and level differences, resolving any gate failures, trying the listening comparison, running the complete check command from a clean installation and publishing test conditions and limitations.

## Review and fixes

A fresh GitHub clone at `dcc9ad3` installed the Python and npm locks, built the production UI and passed the existing four Edge workflows. The new tests then uncovered stereo and timing problems on synthetic pulses.

| Experiment | Result |
| --- | --- |
| Original linked stereo mode | Seven of eight burst configurations missed the 10 to 1 channel separation check. |
| Separate channel processing | Reduced leakage but displaced coincident attacks by up to 197 frames. Rejected. |
| Linked channels with independent phase, standard window | Passed the pulse checks. The generated blend's largest seam change reached 0.3717, above the existing 0.3 limit. |
| Linked channels with independent phase, long window | Reduced the seam change to 0.1228 and preserved the accent pattern. At +2.5% outgoing speed, the padded response was 138 ms short, outside the 90 ms guard. |
| Final renderer | Uses the long window first, retries the standard window if output length or sample validation fails and retains the native fade if both fail. The engine version changed to invalidate old cached audio. No thresholds were relaxed. |

The final candidate used a separate Windows checkout of the staged project files with a new Python environment, a clean npm install and an empty test library. Ruff caught a redundant return in the retry test. Removed it and reran the complete check command. All 61 Python checks passed, including the independent timing, stereo, level and source-boundary tests. The four-bar result retained all 16 hits at 1.48 ms median absolute error. The largest independent pulse displacement was 18.36 ms and the largest paired-channel skew was zero frames. The two previews were both −22.175 LUFS.

I auditioned mono copies of the original, aligned, native-fade and manually edited excerpts. The pause in the original was clear, and the aligned version kept the pulse going. A stereo headphone check is still needed. See the [test setup and listening checklist](../M1.md). Only generated audio was used.

## Acceptance result

The Windows command `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-m1.ps1` passed. The frontend passed 3 unit tests, ESLint, TypeScript, Vite build and all 4 Edge tests, including replay from the end, keyboard control, original versus smart, seek, download, refresh, import, cancellation, deletion and cue edits. npm printed a nonblocking install-script warning for esbuild. No approval settings were changed.

Milestone 1 meets the automated fixture gates. Run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`, open [Relay](http://127.0.0.1:8000) and click **Play demo**. Next, implement playlist imports with explicit local matching, repeats and locks.
