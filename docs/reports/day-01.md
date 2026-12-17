# Day 01 · December 17, 2026 · Hear a transition

## Initial implementation report, before review

Built a two-track listening path on `feature/relay-studio`. The Python service synthesizes two original tracks or accepts a local pair. Shared stereo decoding and mono analysis feed a four-bar plan or short fade. The offline renderer produces two WAVs. The React studio has one transport, waveform lanes, source times, a comparison switch and a download. The first README, Windows launcher and daily roadmap are in place.

During implementation the generated pair yielded local tempo estimates of 120.01 and 121.99 BPM. The first smart preview was 19.93 s with 7.93 s of overlap. The original cut was 28.18 s. These observations do not verify rendered beat placement or listening quality.

Pending review covers `apps/api`, `apps/web`, `scripts`, locks, ignore rules and docs. Validate percussion against the final WAV, timing and stereo, loudness, fallback, imports, cache behavior, keyboard and transport, the production build and a clean Windows startup. Inspect staged files for private data. The GitHub push has not been verified at this point.

## Review and fixes

| Finding | Change and retest |
| --- | --- |
| The ramp left 5.984 seconds of context on the left. | Increased the source margin. Measured 6.234 and 6.258 s around the smart overlap. |
| The smart excerpt was about 0.94 LU louder. | Attenuated the louder final render. Both measured −22.175 LUFS. |
| An outgoing 440 Hz test tone shifted to 438 Hz with the default Rubber Band transient mode. | Switched to mixed transient handling. All four tested rates preserved pitch within 1 Hz and aligned duplicate stereo channels. |
| Bad file messages dropped the extension. | Kept the user-visible filename in errors. Used generated IDs for storage. Retested an invalid second upload. |
| A restart could leave the demo queued indefinitely. | Remove interrupted jobs at startup. Session deletion and explicit cancellation are due on day 2. |
| Edge could start before the server and log Windows socket resets when navigating away. | Added an API health wait and selected the asyncio selector loop. Both browser tests passed on a newly started server. |
| Python lint flagged imports, subprocess handling, a dictionary construction and logging. | Formatted the code and reran Ruff successfully. |

## Final measurements on generated audio

Afterglow measured 120.011 BPM in the outro and Nightfall 121.991 BPM in the intro. The largest estimated downbeat offset across four source windows was 11.91 ms. The blend targeted 121.001 BPM with +0.825% and −0.811% tempo adjustments.

| WAV | Duration | Sample peak | Maximum adjacent sample change at the join boundaries |
| --- | ---: | ---: | ---: |
| Original cut | 28.681 s | 0.8900 | 0.0000 |
| Smart mix | 20.426 s | 0.7652 | 0.2716 |

The smart version overlaps 7.934 s and trims 0.32 s of opening silence. Both files were finite and below full scale. An independent detector on the final PCM found all 16 percussion hits, with 1.47 ms median and 11.50 ms maximum absolute error. All four strongest bar accents were on beat one. The test locates attacks from sample differences, then compares them to a 121 BPM reference starting at the rendered overlap boundary. The measurements describe this fixture only.

I listened to a mono copy of the smart preview and the original join. The natural cut contains a pause. The blended percussion continues through it. Check the stereo WAVs on headphones for clicks, doubled drums, pitch drift and image movement. There are no human preference ratings or real-music evaluations yet.

## Checks

Ran `uv run pytest -q -s` (14 passed), `uv run ruff check apps/api tests`, frontend unit tests (2 passed), ESLint, TypeScript, Vite build and Edge end-to-end tests (2 passed). The browser tests exercised a demo download and local import using generated WAVs. The API tests covered MP3/FLAC import, byte ranges, malformed files and cross-origin rejection. The missing-stretcher fallback rendered a 1.2-second native-tempo fade.

## Clean checkout

The initial code commit `610ca72` was pushed and cloned back from GitHub into a clean directory. Locked Python sync, npm clean install, production build, server startup and both Edge tests passed there. The cold demo-to-WAV test took 26.1 seconds, including analysis warm-up. The WAV reimport test took 3.3 seconds. The remote was empty before this project, so GitHub selected `feature/relay-studio` as its default branch. `milestone/01` tracks the first milestone separately.

Full milestone acceptance remains open for cue selection, half-time and variable-tempo material, cancellation and data lifecycle. [Next task and launch instructions](../../PROGRESS.md).
