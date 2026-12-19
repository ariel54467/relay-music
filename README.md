# Relay

**A local DJ transition studio by Ariel Arella Sugandik.** Hear two songs meet at their natural boundary, then compare the same pair with a tempo-aligned blend. The timeline shows each track's contribution and the reason for the transition.

![Relay showing Afterglow and Nightfall in the transition editor with a 7.93-second overlap](docs/studio.png)

Built with React, TypeScript, Vite, Tailwind CSS and WaveSurfer.js. FastAPI serves the built app and uses SQLite to track offline jobs. NumPy, SciPy, librosa and FFmpeg handle audio on the CPU.

## Try the listening demo

On Windows 11, install Git, uv and Node.js 22.12 or later. From PowerShell in a new directory run

```powershell
git clone --branch feature/relay-studio https://github.com/ariel54467/relay-music.git
Set-Location relay-music
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [the local studio](http://127.0.0.1:8000). The first load synthesizes **Afterglow** and **Nightfall** and warms up the analyzer. Press **Play demo** in the bottom transport. Click **Original cut**, **Fixed fade** or **Smart mix** to restart that version. The four-second Fixed fade joins the natural ending and opening at native tempo. Switching versions preserves the order, and browsing to another transition keeps your comparison mode. Click anywhere on the waveform to seek. **WAV** downloads the selected excerpt. Use **Import tracks** to choose two authorized files together.

After upload, check progress for each file or press **Cancel job**. Queued work stops immediately. A running job finishes its current audio step before cleanup. A failed or cancelled import leaves the previous pair available. Open **Sessions** (the drive icon on narrow screens) to see storage use, cancel a background job or delete a session. Deleting a preview session removes all three WAVs and the record, including filenames and hashes. It leaves your source files and downloaded copies intact.

### Preview a playlist

Choose **Five-track demo** for a deliberately uneven order spanning 98–142 BPM. Or use **Import tracks** to select three or more files, or audio files together with one UTF-8 M3U/M3U8. The browser matches filenames case-insensitively and ignores directories and comments. It never opens manifest paths or fetches URLs. Choose a local replacement for each ambiguous, missing or non-local entry, or skip that occurrence. Repeats keep separate positions.

Select **Preview** to render just one adjacent pair, or choose **Score order** to analyze all listed tracks locally. Clear **Preserve order** to move songs or choose **Optimize order**. **Lock first** keeps the first track in place. **Undo order** restores the previous list. Preview a transition to apply the order in the studio. **Playlist order** reopens the list. The browser keeps the selection until refresh or replacement. The limits are 200 files, 200 entries and a 1 MiB manifest. A batch must also fit the local disk budget.

On the five-track demo, the starting order scores 99.9/400 across four transitions. The suggested order scores 218.2/400 with Rubber Band available. Locking Afterglow first gives 197.0/400. Higher totals reflect the configured heuristics. They have not been tested against listener preferences. See [playlist planning and the local API](docs/planning.md).

### Browse transitions

The order dialog shows analysis progress for each source. Repeated appearances share the same file status. The player at the bottom of the dialog controls the current preview. Opening or closing the dialog leaves playback at its current position. Choosing a different pair loads a new preview, initially paused.

After loading a pair, select any other transition in the sidebar or swipe across the list on narrow screens. With a transition or **Preview** button focused, use the arrow keys to browse, Home or End to jump, and Enter to load. With **Preserve order** cleared, Alt + ↑ or Alt + ↓ on a **Preview** button moves its outgoing song. On the main editor background, Space toggles playback and ← or → seeks two seconds. A failed preview keeps the previous pair and offers **Retry playlist**.

### Set a playlist blend

Expand **Playlist blend** in the order dialog. **Balanced** allows tempo changes up to 3% per track. **Gentle** caps them at 1%. **Native fade** blends for three seconds at the original tempos. Adjust the slider for custom settings. Score the order or optimize it to compare the results.

### Edit a transition

Click **Edit cues** beside the two track names. Set the last source second to keep from the outgoing song and the first to play from the incoming song. Drag the cue sliders, choose a suggested bar or type a time. The dialog estimates how much music the edit removes. **Auto** preserves detected music. **Render preview** makes the edit audible and keeps the original cut at the natural boundaries. To undo it, choose **Reset cues** and render again.

Expand **Heuristic score** in that dialog to see how the outgoing ending fits the incoming opening. The score out of 100 describes the last rendered mix. It combines tempo (30%), harmony (25%), energy (15%), phrase alignment (20%) and timbre (10%). Missing evidence and skipped music reduce the result. Each side shows an estimated local key or **Uncertain**. Tentative estimates can confuse relative major and minor keys. See [how Relay scores a pair](docs/scoring.md) for the formulas and limitations.

Choose **Native fade** to set a Smart mix overlap from 0.5 to 6 seconds without stretching. **Auto blend** uses four-bar matching when possible. The tempo slider limits each track to a change of 0–5% in either direction. Try 0% on the demo to hear the native-tempo fallback. The default is 3%. For local files the browser keeps the selected file handles in this tab and resubmits the pair to the loopback service for each edit. The current pair stays available if a new render fails. Reloading the page returns to the demo.

The generated pair has no external samples. No GPU, streaming account or API key is needed. Initial installation downloads dependencies. With the build and environment in place, restart using

```powershell
uv run --locked uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
```

On a playlist, rendering an edit checks the surrounding blends and keeps the current order. This analyzes the listed sources locally if needed. Repeated songs can have different cues. **Reset cues** returns that transition to the playlist defaults. Changing the order, locks or playlist blend clears individual edits. A failed edit leaves the last preview and its WAV link available.

## How the audio moves

```mermaid
flowchart LR
    F[Generated or local files] --> D[44.1 kHz stereo]
    D --> A[Mono rhythm and section features]
    A --> P[Cue scores and separate safety checks]
    P --> R[Offline transition renderer]
    D --> R
    R --> W[Three WAV previews]
    R --> S[SQLite job metadata]
    S --> U[React and WaveSurfer]
    W --> U
```

The CPU worker analyzes up to 30 seconds at each end of a track. It compares four possible accent positions and estimates tempo from interbeat intervals. Missing beats lower tempo confidence. Phase confidence measures timing scatter and bar confidence measures the gap between competing accent patterns. Relay scores complete four-bar cue pairs with onset support for at least 14 of 16 positions. Auto chooses the highest-scoring eligible pair that preserves the music.

For a compatible pair, FFmpeg runs Rubber Band with linked stereo channels. A two-second tempo ramp borders the overlap. Equal-power gains blend the sources, then a shared gain keeps all three previews below full scale. If tempo is ambiguous, bar evidence is weak, stretching fails or the change exceeds the selected limit, the player explains the short unwarped fade.

The original cut preserves the natural ending and opening. The smart excerpt is shorter because the songs overlap and opening silence can be trimmed. Both include surrounding context. Waveform peaks come from the rendered layers. Beat lines are estimates. The clock above the waveform is relative to the transition.

## Measurements on the generated pair

| Measure | Result |
| --- | --- |
| Local tempo, outgoing and incoming | 120.011 and 121.991 BPM |
| Target and overlap | 121.001 BPM for 7.934 s |
| Median absolute timing error on the final WAV | 1.48 ms over 16 drum hits, none missed |
| Original, fixed and smart duration | 28.681 s, 24.000 s and 20.426 s |
| Integrated level | −22.234 LUFS on each preview |
| Peak sample magnitude | 0.8839 original, 0.8900 fixed, 0.7764 smart |

These are measurements on two deterministic 4/4 instrumentals. The [audio tests](tests/dsp/test_demo.py) detect drum attacks in the final PCM and compare them with the fixture timing. See [Milestone 1 results and listening checklist](docs/M1.md) for the stereo and fallback checks and limitations.

## Development and checks

For the full M1 checks on a clean Windows checkout with Edge, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-m1.ps1`. This requires the FFmpeg Rubber Band filter. Normal playback supports a short fade when the filter is unavailable.

Run these commands from the repository root. The browser tests use Microsoft Edge and the production build. Playwright starts its own server on port 18000 with isolated data in `.relay/test-audio`. For live UI changes, run `npm.cmd --prefix apps/web run dev` in another terminal alongside the API.

```powershell
uv sync --locked
npm.cmd --prefix apps/web ci
uv run pytest -q -s
uv run ruff check apps/api tests
npm.cmd --prefix apps/web run test
npm.cmd --prefix apps/web run lint
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run e2e
```

To inspect decoder and stretch support while Relay is running, run `Invoke-RestMethod http://127.0.0.1:8000/api/health`. Set environment variables in PowerShell before startup to change the defaults.

| Setting | Default | What it controls |
| --- | --- | --- |
| `RELAY_FILE_MB` | 48 | MiB per uploaded file |
| `RELAY_MAX_SECONDS` | 360 | Maximum track length in seconds. The minimum is 12 seconds. |
| `RELAY_MAX_JOBS` | 3 | One running job and up to two queued by default. Also caps concurrent upload requests. |
| `RELAY_DISK_MB` | 512 | MiB for session audio. Each active pair reserves the larger of 32 MiB and the sum of its input sizes. |
| `RELAY_DATA` | `.relay/audio` | Dedicated directory for the local database and session files |
| `RELAY_EXACT_CUTOFF` | 12 | Largest list for subset dynamic programming, from 2 to 15 |

The disk budget covers Relay's session audio. Leave additional free space for SQLite and temporary multipart uploads. The library holds up to 256 sessions including failed and cancelled jobs. When full, Relay asks you to delete a session. It never evicts a saved pair automatically. Use one server process per data directory.

`POST /api/tracks` accepts two `files` fields. Poll `GET /api/jobs/{id}` for the ordered `files` results and the pair's status. Use `DELETE /api/jobs/{id}` to cancel. Wait for `cancelled` before removing the record via `DELETE /api/sessions/{id}`. The ID is the same for both. `GET /api/sessions` lists all local sessions, used bytes and additional reservations. Busy sessions return HTTP 409 on deletion. A full queue returns 429 and insufficient local storage returns 507.

## Scope and privacy

Both `POST /api/demo` and `POST /api/tracks` accept optional query parameters. For example, `/api/demo?end=46&entry=2.3&tolerance=0.03` keeps the first 46 seconds of the outgoing source and starts the incoming source at 2.3 seconds. Omit either time for automatic selection. Use a decimal fraction for tolerance. Set `fade=3` to request a three-second native blend. Omit `fade` for automatic selection.

Relay plans a playlist and renders excerpts one transition at a time. Full-length export and preference learning are [planned](docs/ROADMAP.md). The 4/4 assumption favors steady instrumental recordings. Musical quality needs listening tests.

Use files you have permission to process. Audio stays on the loopback service. The worker removes input copies after processing. Rendered excerpts, section measurements, filenames, hashes and job metadata stay in the local library until deleted. Deleting a playlist analysis also removes its dependent plans. Delete previews separately. To clear the entire library, stop the server with Ctrl+C, then remove its dedicated data directory. Do not expose this development server to a network.

The Python lock includes imageio-ffmpeg. The Windows FFmpeg binary used for development enables GPL components including Rubber Band. Check the exact binary's licensing and corresponding source obligations before redistributing a bundled build. This repository contains source and dependency locks, with no native executable or user music.

See [progress](PROGRESS.md), [daily reports](docs/reports/) and [local API docs](http://127.0.0.1:8000/docs).
