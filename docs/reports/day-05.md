# Day 05 · December 18, 2026 · Local playlists

## Initial implementation report, before review

Added a tab-local playlist importer and order dialog. The web app accepts multi-file selections and an optional UTF-8 M3U or M3U8. It matches basenames against selected files, assigns distinct occurrence IDs, offers manual resolution and supports order and first-position locks. Only the chosen adjacent pair goes to the existing local worker. The API can synthesize five instrumental sketches and cache demo previews by their ordered source IDs.

Pending review covers the matching rules, lock behavior, ambiguous and missing filenames, repeat handling, demo generation, keyboard and narrow layouts, regression tests and storage privacy. Ordering optimization and batch analysis are future work.

## Review and verification

Reviewed playlist resolution, mobile bounds, cache keys and generated files. Fixed the resolved-entry label and blocked URL-like single-letter schemes. Passed 62 Python tests, 7 frontend tests, production build and 6 Edge workflows. Ruff suggested pairwise in the new fixture test. Corrected it, then reran Ruff and the fixture test successfully. Both repeated file positions and first-track locks survived preview selection.

The manifest stays in the browser. Files are analyzed one adjacent pair at a time. No automatic optimization is active. Run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1`, then click **Play demo** or **Five-track demo**. Next, extract section features and evaluate directed heuristic scores.
