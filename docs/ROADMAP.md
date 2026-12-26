# Relay development plan

Work starts December 17, 2026. The next 19 sessions start at 19:00 Asia/Taipei, weekends included. These dates are targets. A paused task keeps its number until verified. Finish its review before starting the next one.

Days 01–11 retain their original results. [Day 12](reports/day-12.md)
adds the adaptive path alongside the established four-bar comparison.
The rows below retain the target dates. Early implementation of A/B playback
and storage leaves the human evaluation milestones open.

| Day | Taipei date | Daily task and exit check |
| --- | --- | --- |
| **M1** | **Dec 17–20** | **Hear a transition · 4 days** |
| 01 | Dec 17 | Ship the runnable two-track demo, stereo decode and shared analysis, smart and original WAVs, a first comparison UI and portfolio README. Measure the generated pair. |
| 02 | Dec 18 | Harden local imports and storage. Test MP3, WAV, FLAC, mono, odd sample rates, malformed and clipped files, silence and short tracks. Bound analysis jobs, implement cancellation, deletion and disk limits. |
| 03 | Dec 19 | Refine intro/outro tempo and bar confidence, search cue alternatives, expose edits and tempo tolerance, and test for missing beats, pickups and dangerous stretches. |
| 04 | Dec 20 | Close the M1 acceptance gate. Verify rendered drum timing, latency, stereo, loudness, true boundaries, fallback, replay, seek, refresh and fresh Windows install. Publish results and listening checklist. |
| **M2** | **Dec 21–24** | **Choose playlist order · 4 days** |
| 05 | Dec 21 | Import many tracks and local M3U/M3U8. Handle ambiguous and missing matches, repeats and locks. Generate an awkward playlist of 4–6 tracks. |
| 06 | Dec 22 | Compute section features, key confidence, harmonic compatibility and directed cue scores. Document weights, test monotonicity and missing evidence. |
| 07 | Dec 23 | Implement subset DP and deterministic greedy plus local improvement. Check against exhaustive paths and guarantee the original-order baseline. |
| 08 | Dec 24 | Integrate versioned analysis, plan and render API and SQLite cache. Enforce locks and valid middle-track overlaps. Check ordering in the browser. |
| **M3** | **Dec 25–29** | **Listening studio · 5 days** |
| 09 | Dec 25 | Build the responsive playlist editor with import status, selection, keyboard support and a persistent transport. |
| 10 | Dec 26 | Compare original, fixed and smart transitions independently of order. Test reorder, cue dragging, blend changes and reset. |
| 11 | Dec 27 | Replan edited edges, validate neighbors, invalidate stale exports and add tested mode presets and custom settings. |
| 12 | Dec 28 | Compare adaptive windows, techniques and feasible playlist neighbors. Validate rendered PCM with bounded retries. Stream an adaptive full mix in bounded chunks with range seeking and verified WAV/JSON offsets. |
| 13 | Dec 29 | Audit keyboard, accessibility, mobile and 200-entry planning performance. Review bass handoff, EQ, phrase cues and splice quality on authorized recordings. Validate a vocal detector before exposing activity. Keep unreliable emotion estimates unavailable. |
| **M4** | **Dec 30–Jan 2** | **Learn from comparisons · 4 days** |
| 14 | Dec 30 | Audit the shipped randomized A/B player for presentation leaks and loudness bias. Compare original, fixed, legacy and adaptive treatments with consenting listeners. Record counts, ties and skips. |
| 15 | Dec 31 | Add independent next-song trials with a shared outgoing track. Keep transition and personal judgments separate. Audit track-disjoint splits, duplicate encodings and deletion. |
| 16 | Jan 1 | Build reproducible logistic regression and XGBoost comparisons and synthetic pipeline tests. Consider neural ranking only with adequate independent human data. |
| 17 | Jan 2 | Check baseline gates, uncertainty, missing models, safety and held-out evidence. Keep ML inactive without sufficient human results. |
| **M5** | **Jan 3–5** | **Verify and package · 3 days** |
| 18 | Jan 3 | Run the adversarial audio and failure matrix, compare measured baselines, profile render time and memory, and separate synthetic from listener results. |
| 19 | Jan 4 | Verify from a fresh checkout, including lint, build, unit tests, browser demo-to-export, API examples, deletion and Windows dependency checks. |
| 20 | Jan 5 | Resolve remaining findings, rerun gates and publish the portfolio README, architecture, results, limits, attribution, commands and 60-second walkthrough. |

Future echo, filter, drop, vocal-to-instrumental, stem and generative
transitions need distinct renderers, safety checks and listening tests before
they appear in the studio.

## Daily handoff

1. Read the latest checkpoint and report. Work on the first unfinished task on `feature/relay-studio`. Preserve unrelated changes.
2. Write the initial report in `docs/reports/day-NN.md` as soon as implementation ends, before review. Include the intended behavior, files and unverified claims.
3. Inspect the diff and run the appropriate checks. Record findings, fix issues and rerun. Append results and remaining limitations to the same report.
4. Update `PROGRESS.md` with the next exact action and launch commands. Commit reviewed project files. Push to `feature/relay-studio` and the active milestone branch (`milestone/01` through `milestone/05`). Keep local recordings, data, secrets and automation settings private.
5. At 8% remaining in either Codex usage window, stop development and checkpoint the current task, pending review and next action. Resume only after the relevant reset and a fresh usage check. Never mark unfinished work complete.
