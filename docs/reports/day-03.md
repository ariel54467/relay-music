# Day 03 · December 18, 2026 · Cue search and manual edits

## Initial implementation report, before review

The first implementation adds beat support, gap counts, phase spread and pulse ambiguity to `audio/analysis.py`. The new `audio/cues.py` searches complete four-bar windows. `audio/mix.py` uses the requested boundaries for the smart preview and retains the true boundaries for the original. The API and worker pass through optional source times and a tempo limit. The studio has an Edit cues dialog with confidence, suggested times, manual input and reset. New tests cover the DSP, API and browser behavior.

An early DSP run found a 0.3084 adjacent-sample change at a seam when the outgoing cue was computed from file duration. Restored the detected downbeat as the anchor. Verification is pending for that fix, edits on local files, cache separation, fallback, mobile layout, timing and all regression checks. No listening or real-recording claim is made here.

## Review and fixes

- The corrected anchor restored the smart seam to 0.2716. The demo again measured 1.47 ms median and 11.50 ms maximum absolute timing error over 16 hits. The original and smart excerpts were 28.681 and 20.426 seconds and both measured −22.175 LUFS.
- A 50 ms manual displacement could have been labeled beat matched. Edits must now be within 12 ms of a suggested boundary to qualify. A test checks that larger displacements retain the requested source times with a native fade.
- The existing studio occupied port 8000. Playwright now uses a separate loopback server on port 18000 with its own data. An older server serving a new build disables the cue button until restart.
- Reviewed the cue dialog, desktop studio and narrow viewport. The demo cache separates tolerance and boundary choices. The browser retained the selected local files through re-render, cancellation and deletion.

## Checks and limitations

Passed 51 Python tests, 3 Vitest tests, 4 Edge tests, Ruff, ESLint, TypeScript and Vite build. Coverage includes pickup accents, missing beats, tempo changes, ambiguous octaves, local holes, silent tails, manual edits, original boundaries, clipping and duration limits. All signals were generated. The confidence values are heuristic and the sustained-energy estimate does not classify voices or instruments. The skipped-time estimate uses the first and last samples above a fixed threshold. A deliberate edit can still cut music.

Run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`. Open [Relay](http://127.0.0.1:8000), press **Play demo** and try **Edit cues**. Next, verify the entire milestone from a clean Windows checkout and publish a reproducible listening checklist.
