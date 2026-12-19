# Day 09 · December 20, 2026 · Playlist navigation

## Initial implementation report, before review

Added a transition navigator, per-source status in the order dialog and
playback controls connected to the existing audio element. Intended behavior
includes vertical navigation on desktop, a horizontal list at smaller widths,
focus movement with arrows, Home and End, Enter to load a pair, Alt with up
or down to reorder and a retry action after an unsuccessful preview.
Changes are in `apps/web/src/{main,PlaylistEditor,PreviewControls,TransitionList}.tsx`,
`audio.ts`, `playlist.ts`, `style.css` and playlist unit and browser tests.

Pending review covers selection and lock handling, duplicate names, keyboard
focus, long lists, playback continuity, failure recovery, mobile bounds,
screenshots and regression tests. No backend changes intended.

## Review

Reviewed the diff, both new components and Edge screenshots at desktop and
phone widths. Initial tests passed for arrow navigation, keyboard reorder,
preview loading and shared playback. Adding 200 occurrences of one invalid
file exposed a layout problem. Focusing the final transition could hide the
transport. Gave the list its own scrolling container. The test now checks
all 200 status rows, the last available transition, player visibility and
reopening the draft after a failed preview.

The first mobile capture showed the start of the list while the fourth
transition was selected. Added a resize observer to keep the active item
visible after a layout change. Instrumentation found that full-page capture
itself reset the horizontal offset from 616 to zero in Edge. Removed the
diagnostic code. The test now verifies visibility in the live page and
uses a viewport screenshot. The keyboard can tab past the transition list
in one step.

## Final verification

Passed 9 Vitest tests, ESLint, TypeScript, the production build and all 9
Edge workflows with one worker. Reviewed the final narrow captures. At
390 px the active Streetlights → Nightfall transition is visible. At 360 px
the dialog keeps the player visible while focused on transition 199. The
test also checked one audio element and continued playback on close.
Backend files were unchanged, with 135 Python tests passing in Day 08.

Day 09 is complete. Testing used generated and deliberately invalid inputs.
Playback checks were mechanical. Launch with the [README](../../README.md)
instructions. Next, add the fixed crossfade comparison, draggable source
cues and adjustable blend length. Check that comparison never changes order.
