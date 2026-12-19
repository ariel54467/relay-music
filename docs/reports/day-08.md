# Day 08 · December 20, 2026 · Planning and preview API

## Initial implementation report, before review

Added versioned playlist analysis, order planning and planned edge preview to
the local queue in `apps/api/relay/{main,jobs}.py`. Section data should be
cached in SQLite by source digest and analysis version. The new
`planning/playlist.py` should preserve occurrence IDs, honor locks, verify
middle-track overlaps including tempo ramps and compare adjusted scores with
the supplied order. The audio analysis and mix modules carry versions and
render a server-selected transition.

The playlist dialog and web request helpers now offer scoring, optimization,
undo and planned previews. Session controls distinguish analysis from
independent previews. Added API, planner and Edge tests. All claims are
pending review, including persistence, cancellation, deletion, changed
sources, repeated tracks, score parity, responsive layout and regressions.

## Review and verification

The first targeted run passed seven tests. The full run found that a new
test module shared a filename with a DSP test. Renamed it to
`test_playlist_api.py`. Filtered ineligible cues before scoring to avoid
repeating that work across every playlist edge. Added a stale-analysis check
on planning and rendering, a partial cancellation test and a planned local
preview to the browser test. Reviewed the diff and desktop and phone
screenshots. Documented the [API and limits](../planning.md).

The final checks passed 135 Python tests, Ruff lint and formatting, 7 frontend
tests, ESLint, TypeScript, production build and 7 Edge workflows. Used the
installed virtual environment and Vite runner described in Day 06. Playwright
ran with one worker and a private test library on loopback port 18107.
The test server was stopped after the run.

Edge verified 99.9 → 218.2/400 with a free first position and 99.9 → 197.0
when Afterglow stayed first. The three-entry local playlist submitted only
two listed files for analysis and previewed both appearances in their correct
positions. A changed upload was rejected in the API tests. The 16 s and 18 s
middle-track fixtures required a shorter transition. Both four-bar blends
fit the 20 s and 32 s fixtures. The generated pair retained all 16 hits with
1.48 ms median absolute timing error.

Day 08 closes Milestone 2. Tests used generated material and mechanical
browser playback. No listening preference evidence was collected. The
pairwise optimum can change after overlap repairs. Full mix export and
learning remain inactive. See the [README](../../README.md) to launch.
Next, make the playlist and transition selection easier to operate while
listening, add per-source progress and check the keyboard and small screens.
