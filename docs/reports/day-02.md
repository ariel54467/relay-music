# Day 02 · December 18, 2026 · Local imports and storage

## Initial implementation report, before review

The five new job tests initially failed against Day 1. The job module did not exist and DELETE on an unknown job returned 405. The implementation now targets a single worker with bounded admission, immediate queue cancellation, cooperative stops during processing, and cleanup before a final state becomes visible. One pair uses one ID for the job, files and session. The intended storage policy reserves workspace for active pairs and asks the user to delete saved sessions when full.

The changes span `apps/api/relay/main.py`, `jobs.py`, audio decoding and rendering, and the React studio, session dialog and API client. Tests cover the job lifecycle, file inputs and browser workflow. The Playwright server uses a separate test library. The README describes controls, local limits and deletion.

These behaviors still need review. Check cancellation races, partial WAVs, restart recovery, quota accounting, legacy sessions, input validation, preview access and the UI on desktop and mobile. Run the Python, TypeScript, lint, build and Edge checks. Inspect the publication list before committing. No review results or real-recording evaluations are claimed at this stage.

## Review and fixes

| Finding | Change and verification |
| --- | --- |
| A renderer can finish writing after a cancellation request. | The worker checks for cancellation between steps and again under the queue lock before publishing. A test renderer wrote a late second WAV. The session ended cancelled with no result or files. A separate test interrupted the real renderer between writes. |
| Partial input copies and failed SQLite writes can leave files or stop the worker. | Save a recoverable row before copying. Roll back failed copies, remove unpublished previews and report interrupted jobs as failed even if the final database write fails. Simulated failures allowed the next job to run. |
| A restart can encounter old sessions that lack per-file records. | Recover names from the saved track list. A simulated restart removed queued, running and cancelling remnants and retained the completed session record and its two test files. |
| Deleting a session during a range response can race the file reader. | Hold a reader count through the response. Deletion returned 409 while a reader was active and 204 after release. The old audio URL then returned 404. |
| Resampling can attenuate a full-scale source peak. | Check peaks on both sides of conversion. A full-scale impulse at 96 kHz and a float WAV above full scale both produced clipping warnings. |
| A single error could obscure the second file's result. | Process both files independently and name each failure. The phone layout passed with a long filename. A rejected empty file leaves its partner marked skipped. |
| Browser tests previously reused the running studio. | Playwright starts its own loopback server and writes only to the test library. Reviewed the desktop, phone, error and session screenshots. The README screenshot now shows Sessions. |

## Verified results

- `uv run --locked pytest -q -s --tb=short` passed 41 tests. The suite covered MP3, WAV and FLAC, mono duplication, stereo impulses at 8, 11.025, 37.8, 96 and 192 kHz, clipping, malformed data, invalid samples, silence, length limits, quota recovery, cancellation, cleanup and playback ranges. After resampling, both test impulses landed within one 44.1 kHz frame of their reference times.
- Ruff lint and format checks passed after correcting a nested context manager and import order. The frontend passed 2 Vitest tests, ESLint, TypeScript and the Vite production build.
- All 3 Edge tests passed. The browser played, switched, sought, restarted, downloaded and refreshed the generated pair. It cancelled an import, retried the same WAVs, played them, removed the current session and reloaded the demo. It displayed two malformed-file errors and handled an empty upload. The API schema, example, health endpoint and static app also loaded in an empty temporary library.
- The generated smart blend measured 20.426 seconds with all 16 drum hits present. Median absolute error was 1.47 ms and maximum error was 11.50 ms. The two previews measured −22.175 LUFS each. Original and smart sample peaks were 0.8900 and 0.7652. These results describe generated fixtures only.

## Limits and next step

The single worker accepts three jobs including waiting work by default. Cancellation is available after upload and takes effect between processing steps. A native analysis or stretch call can delay cleanup. The default 512 MiB session budget reserves at least 32 MiB per active pair. Leave room for temporary multipart uploads and SQLite separately. The 256-session cap includes cancelled and failed records. Delete unwanted records in **Sessions**. Use a single server process per library.

No real recordings or human listening judgments were evaluated today. To listen, run the following from the repository root.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [the studio](http://127.0.0.1:8000) and click **Play demo**. Compare the original pause with the four-bar blend and listen for clicks, doubled attacks and stereo drift. Next, start Day 03 with missing-beat and pickup tests before changing cue selection. See [progress](../../PROGRESS.md).
