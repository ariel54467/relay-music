# Day 07 · December 20, 2026 · Playlist sequencing

## Initial implementation report, before review

Started on `feature/relay-studio` from Day 06. Wrote an exhaustive open-path
reference in `tests/planning/test_sequence.py`, then added the independent
ordering solver in `apps/api/relay/planning/sequence.py`. It accepts a directed
score matrix and distinct playlist occurrence IDs, including repeated sources.
It should honor both order locks and retain the input order on a tie or loss.

The intended default is subset dynamic programming through 12 entries, with a
configurable upper bound of 15. Longer lists use deterministic multi-start
greedy search followed by directed single-entry relocation. Review, performance
measurements, comparison against the exhaustive reference, demo scoring and
regression checks are pending. The browser and worker still handle pairs.

## Review and verification

Reviewed the solver, tests and staged changes. Ruff caught one import grouping
error. Fixed it and added regressions for a greedy trap (19 → 23 on relocation)
and for an input order stronger than every greedy seed. All 127 Python tests
passed, including 42 exhaustive comparisons for sizes 2–8 across three seeds
and both lock settings. Ruff lint and formatting passed. Used the installed
Windows environment and temporary folder setup from [Day 06](day-06.md).
No web changes in this step.

On the generated playlist, summing the four directed transition scores gave
99.919/400 in the starting order. Both solvers and an independent enumeration
of all 120 orders found 218.195 with Overpass → Streetlights → Nightfall →
Afterglow → Low Tide. Locking Afterglow first gave 197.008, the maximum over
24 legal paths. These are heuristic scores, with no listener evaluation.

On one seeded random matrix per size, ordering alone took about 34 ms for 12
entries, 512 ms for 15 (raised cutoff) and 45 ms for 200 with greedy search.
These measurements exclude audio analysis and edge scoring. The exact solver
uses O(n² 2ⁿ) time and O(n 2ⁿ) space. The larger search tries each free start,
retains the strongest path including the input and makes up to 24 improving
single-entry moves. It can miss the optimum. Ties keep the original order.

Day 07 is complete. Day 08 needs to connect the solver to analysis, validate
both overlaps of a middle track, cache results with versions and check plan
and render behavior in the browser. Launch instructions remain in the
[README](../../README.md).
