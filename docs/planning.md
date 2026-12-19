# Playlist planning

A playlist has one ID per occurrence. Two appearances of the same file can move independently. A plan uses the score of the ending of each track against the next opening. It sums exactly **n − 1** transitions. It does not loop back to the start.

**Score order** keeps the supplied order. **Optimize order** compares it with alternatives. With **Lock first** the first occurrence cannot move. The solver in [sequence.py](../apps/api/relay/planning/sequence.py) maximizes the sum of pair scores by subset dynamic programming up to 12 occurrences by default. Above the cutoff, it tries each possible first free occurrence, greedily follows the best unused neighbor and improves the best path with up to 24 single-track moves. Input positions break ties. This larger search can miss the optimum.

The playlist planner then checks each middle track on its own source clock. The previous entry plus its overlap times the incoming rate and its tempo ramp must end by the next exit minus the outgoing ramp. A conflict replaces the outgoing blend with a short fade at the natural boundaries. Both the starting order and the suggested order get this check. The starting order wins ties and any loss after adjustment. The exact search guarantee applies to the independent pair matrix. Neighbor adjustments can change its ranking.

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

## Storage and limits

One worker processes the audio. It keeps at most one decoded source at a time during batch analysis. It checks per-file limits and the combined disk reservation. Leave space for temporary multipart files and SQLite in addition to the audio budget. Plans count toward the session limit.

The SQLite cache stores measurements by content hash and analysis version. Only successful analysis sessions own cache rows. Each owner has a copy so deleting one session cannot break another. Plan reuse also requires the same engine, analysis job, input order, locks, tempo limit, search cutoff and stretch availability. Demo previews are reused when their WAVs still exist. Uploaded preview pairs are checked on each request. The browser discards a displayed plan on manual moves or individual cue edits.
