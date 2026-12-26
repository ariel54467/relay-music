# Playlist planning

A playlist has one ID per occurrence. Two appearances of the same file can move independently. A plan uses the score of the ending of each track against the next opening. It sums exactly **n − 1** transitions. It does not loop back to the start.

**Score order** keeps the supplied order. **Optimize order** compares it with alternatives. With **Lock first** the first occurrence cannot move. The solver in [sequence.py](../apps/api/relay/planning/sequence.py) maximizes the sum of pair scores by subset dynamic programming up to 12 occurrences by default. Above the cutoff, it tries each possible first free occurrence, greedily follows the best unused neighbor and improves the best path with up to 24 single-track moves. Input positions break ties. This larger search can miss the optimum.

In the legacy mode the playlist planner then checks each middle track on its own source clock. The previous entry plus its overlap times the incoming rate and its tempo ramp must end by the next exit minus the outgoing ramp. A conflict replaces the outgoing blend with a short fade at the natural boundaries. Both the starting order and the suggested order get this check. The starting order wins ties and any loss after adjustment. The exact search guarantee applies to the independent pair matrix. Neighbor adjustments can change its ranking.

## Adaptive planning

Set `adaptive` to true on a plan or a single edit. The engine compares
2, 4, 8 and 16 bars, subject to complete measured 4/4 windows, adequate
source context, tempo confidence ≥0.85, phase confidence ≥0.68, bar confidence ≥0.18
and ≥87.5% beat support. It tests the midpoint and both native tempos
clamped to the permitted intersection. It keeps the best target and cue
per technique and length. Automatic cues cannot remove detected music.
Manual times remain limited to the first or last 30 seconds.

Short fades of 0.5 and 1.2 seconds and declicked cuts remain available.
Automatic linear ambient blends of 3 or 6 seconds require fewer than one
detected attack per second and at least 60% signal coverage in both windows.
The listener can also request a linear ambient blend directly. Phrase
selection needs evidence of structural change. See [adaptive scoring](adaptive-scoring.md).

A dynamic program over the edges of an order selects the highest total
among compatible options. Each adaptive middle track retains at least 50 ms
of native time outside both overlaps and tempo ramps, including space for
the continuous renderer to join source audio. A pinned candidate cannot
move to make space. The exact solver starts with the independent pair upper
bound. If that path loses points to conflicting neighbors, the subset search
also retains feasible suffixes with different start times. Above the cutoff,
the directed search proposes an order and Relay compares it with the input
after fitting their transitions. Ties keep the original. The solver works over
retained candidates. Runtime validation can still change a transition.

## Local API

Each POST returns a job. Poll `GET /api/jobs/{id}` until ready, failed or cancelled. A job ID is also a local session ID. Use `DELETE /api/jobs/{id}` for cancellation and `DELETE /api/sessions/{id}` to remove a completed record.

1. Send `POST /api/v1/analysis/demo` for the five generated tracks. For imports, send each selected source as a multipart `files` field to `POST /api/v1/analysis`. The result lists sources in submission order. Repeats can share a source. Only submit audio, never manifest paths.
2. Send `POST /api/v1/plans` with the completed analysis ID, distinct occurrence IDs and zero-based source indices. The example uses the first three sources and plays source zero twice. Replace the UUID with your job ID.

```json
{
  "analysis_id": "0c177da2-2f0c-4ab4-be20-826dd020ef2b",
  "entries": [
    {"id": 7, "source": 0},
    {"id": 2, "source": 1},
    {"id": 8, "source": 0},
    {"id": 6, "source": 2}
  ],
  "preserve": false,
  "lock_first": true,
  "tolerance": 0.03
}
```

3. Inspect `result.order`, `sources`, `baseline`, `total`, `adjusted` and `edges`. Send `POST /api/v1/render/{plan_id}/0` for the first transition. For imports include the two original files in the planned order. Relay checks their SHA-256 hashes. For the demo send an empty body. Use the returned preview URLs once ready. A failed stretch can still produce a shorter fade. The rendered job reports the actual result.

## Playlist blends and edits

The playlist default is **Balanced**, with automatic matching and a 3%
per-track tempo limit. **Gentle** lowers that limit to 1%. **Native fade**
sets a three-second overlap with no tempo change. Move the slider to choose
a custom limit or fade length. The plan accepts `tolerance` from 0 to 0.05
and an optional `fade` from 0.5 to 6 seconds.

To edit an existing order, send its ordered entries, the same analysis ID
and `preserve: true` to the planning endpoint. The `edits` object keys are
outgoing **occurrence IDs**. For example, add the following field to a
preserved request to edit the first transition of the example above.

```json
"edits": {"7": {"end": 46, "entry": 0.5, "tolerance": 0.03, "fade": 2.5}}
```

Each edited edge gets its own settings. Include previous edits to keep them.
The final occurrence has no outgoing transition. A conflict with an edited
transition fails the new job and identifies the two adjacent transitions.
The previous preview remains usable. On success, render with the returned
plan ID. The studio disables its WAV link during the job and replaces it
only after rendering succeeds. Older sessions and any files you already
downloaded remain separate.

## Adaptive previews, full mixes and listening trials

- Send `POST /api/demo?adaptive=true` or use the same settings on
  `/api/tracks`. Set optional `bars` to 2, 4, 8 or 16. Select `technique`
  from `auto`, `beat`, `phrase`, `bass`, `eq`, `ambient`, `native` and `cut`.
  Use `fade` only for native seconds. Send a returned
  `alternatives[].candidate_id` as `candidate` with the same source pair
  and settings. A playlist edit uses the same fields. A changed search can
  invalidate that ID. Planned previews split spare middle-track time between
  neighbors to avoid colliding retries.
- Send `POST /api/v1/export/{plan_id}` for a plan whose edges all use Adaptive.
  For imports send each analysis file in analysis order, including unused
  sources once and excluding extra copies for repeated occurrences. Relay
  checks hashes, decodes at most two tracks at a time and writes PCM16 in
  chunks of up to one second. Each validated overlap includes its tempo
  ramps or cut guard. At most 100 ms of matching native context on each
  side crossfades into the track body. Source gains interpolate between joins.
  The full mix and pair previews may have different levels.
- Poll the job as above. Fetch `result.wav` with HTTP Range support and
  `result.cues` for JSON. Frame intervals are zero-based and half-open at
  44,100 Hz. `sources` contains occurrence and source ranges. `names` follows
  playback order. Transition start and end mark the actual overlap, excluding
  the ramps. The sheet records attempts, selected method and final timings.
  The worker reserves input storage plus a conservative WAV bound and 2 MiB
  for JSON. Shorten a playlist that exceeds disk or standard WAV limits.
  Deleting an export removes both artifacts. An export is an independent
  snapshot after completion.
- When a preview has `comparison: true`, send
  `POST /api/v1/comparisons/{job_id}`. Its response contains an opaque
  trial ID and randomized `a` and `b` playback URLs. The worker has prepared
  equal-length, level-matched clips centered around the two transitions.
  Send `POST /api/v1/feedback` with `id`, a random UUID `listener`, `choice`
  (`a`, `b`, `tie`, `skip`) and `objective` (`transition` or `personal`).
  The mapping and response remain local. Each trial accepts one response.
  `DELETE /api/v1/feedback` clears all responses and open trials.
- Track hashes assign a deterministic held-out group of roughly 20% before
  pairing. Mixed-partition pairs are marked excluded. Reversed pairs and
  renders of identical sources stay together. Alternate encodings of the
  same recording require additional grouping before any future training.
  Skips and ties are distinct. These comparisons cannot train next-song
  selection. That objective requires separate trials with one outgoing
  source and two different incoming sources. No learning runs here.

## Storage and limits

The [200-entry benchmark](reports/day-13.md#planning-200-entries) measures
planning time and Windows process memory for preserved and optimized orders
on generated beat grids. It excludes audio analysis and rendering.

One worker processes the audio. It keeps at most one decoded source at a time during batch analysis. It checks per-file limits and the combined disk reservation. Leave space for temporary multipart files and SQLite in addition to the audio budget. Plans count toward the session limit.

The SQLite cache stores measurements by content hash and analysis version. Only successful analysis sessions own cache rows. Each owner has a copy so deleting one session cannot break another. Plan reuse also requires the same engine, analysis job, input order, locks, tempo limit, search cutoff and stretch availability. Demo previews are reused when their WAVs still exist. Uploaded preview pairs are checked on each request. The browser discards a displayed plan on changes to the order, locks or playlist blend. Individual edits keep the order and generate a plan that includes those edits.
