# How Relay scores a pair

Open **Edit cues** and expand **Heuristic score**. This is a compatibility estimate out of 100 for the rendered Smart mix. An edit takes effect after **Render preview**. It is not a probability or a measure of listening quality.

## Adaptive scoring

Choose **Try adaptive** or enable **Adaptive** under **Playlist blend**.
The planner scores each feasible pair of source intervals before comparing
playlist orders. The experimental defaults in [AdaptiveWeights](../apps/api/relay/planning/adaptive_score.py)
are rhythm 20%, phrase and structure 20%, vocal compatibility 15%, harmony 15%,
energy 10%, frequency 8%, timbre 5%, loudness 4% and emotion 3%.

Each available component contributes its score times confidence times weight.
The full configured weight sum normalizes the result. Processing and skipped
content reduce it further. Low confidence, missing evidence and inapplicable
components have distinct status fields. A cut uses flanking evidence.
An unresolved severe conflict removes a candidate even if its related
weight is zero. [Adaptive formulas and uncertainty](adaptive-scoring.md)
and [rendered audio checks](render-validation.md) describe the two stages.
Changes in these scores cannot establish a listener preference.

## Legacy listening windows

The following five-component formula remains available for comparison.

For A → B the scorer uses A's last 30 seconds and B's first 30 seconds, or the whole track when shorter. Reversing the pair changes those windows. Analysis runs on the 22,050 Hz mono copy. Rendering still uses stereo at 44,100 Hz.

Each window provides a linear RMS envelope every 2,048 samples, integrated mono loudness in LUFS, detected onsets per second, mean spectral centroid in Hz and the means of MFCCs 1 through 12. Coefficient zero is excluded to reduce sensitivity to gain. The spectral summaries use 8,192-sample Fourier windows and omit frames below 1% of peak frame RMS. These section summaries are available even if beat tracking fails. To reject small fluctuations in held chords, density counts attacks with onset strength of at least 0.5. A tempo needs at least nine tracker positions with that much nearby evidence.

## Key and harmony

Relay groups prominent spectral peaks from 100 to 3,000 Hz by nearest pitch class and normalizes the resulting 12-bin chroma to unit sum. It compares the profile against all 24 rotations of the major and minor Krumhansl–Kessler templates by Pearson correlation. A key needs at least three bins with 8% each, a peak of at least 15%, a winning correlation of at least 0.55 and a lead of at least 0.04 over second place. Confidence is the smaller of the winning correlation and the lead divided by 0.20. These are heuristic thresholds. Weak evidence gives **Uncertain** and removes harmony from the comparison.

The editor marks an accepted key with confidence below 0.40 as **tentative**. It still contributes the table value. Relative keys can be hard to distinguish. For example, Relay favored D major in the B minor Streetlights sketch. An unknown key contributes no harmony evidence.

| Relationship | Example in either direction | Harmony |
| --- | --- | --- |
| Same tonic and mode | A minor and A minor | 1.00 |
| Relative major and minor | C major and A minor | 0.90 |
| Neighboring fifths in the same mode | A minor and E minor | 0.80 |
| Other known pair | A minor and B♭ minor | 0.20 |
| Either key uncertain | Sparse or ambiguous passage | Unknown |

## Components and penalties

Each available component ranges from 0 to 1. Higher means a closer match. The defaults live in [Weights](../apps/api/relay/planning/score.py). Python callers can pass a different `weights=Weights(...)` to `plan` or `render`. Weights must be finite, nonnegative and have a positive sum.

| Component | Default | Normalization |
| --- | ---: | --- |
| Tempo | 0.30 | exp(−abs(ln(BPM A / BPM B)) / 0.06). Requires positive finite tempos, confidence ≥ 0.85 and no subdivision ambiguity or ratio from 1.9 to 2.1. |
| Harmony | 0.25 | Look up the two section keys above. |
| Energy | 0.15 | exp(−mean of three distances). Use the absolute LUFS difference divided by 6, the absolute log₂ ratio of (1 + onsets per second), and the absolute difference in overlap RMS levels in dB divided by 6. |
| Phrase alignment | 0.20 | Take the lowest beat and bar phase confidence across the two sections. Multiply by the smaller fraction of supported beats and divide by (1 + product of mean sustained amplitudes / 0.01). Requires usable tempo and a four-bar candidate. |
| Timbre | 0.10 | exp(−mean of two distances). Use the absolute log₂ ratio of spectral centroids and the root mean square difference of the 12 MFCC means divided by 20. |

Renormalize the weights over available components to compute a weighted mean. Multiply by the fraction of configured weight with evidence, then by exp(−seconds of music skipped / 20) and by 100. With no weighted evidence the result is zero. For example, perfect matches with unknown harmony and no edits score 75 with the defaults. Skipped time counts both tracks and excludes trimmed silence.

Beat support, sustained energy and RMS vary with the cue pair. The key describes the section, so a late chord change can still clash. Scores rank the four-bar candidates that meet the boundary rules. Ties favor less skipped music, stronger support, less simultaneous sustained energy and less trimming. Automatic selection protects the detected opening and ending. Manual edits constrain which cues are eligible.

The renderer checks rhythm reliability, stretch limits and backend availability separately. If it uses a short native fade, Relay scores that fade's source windows and marks phrase alignment unknown. Energy is unknown if the overlap extends beyond the measured RMS frames or loudness is unavailable. A high score never authorizes stretching. The worker returns the breakdown under `result.plan.score` and the two keys under `result.cues.confidence` when a job is ready.

[Playlist planning](planning.md) adds directed scores across adjacent pairs. There is no vocal detector or learned ranking. The probes use generated instrumentals, chords and synthetic signals. Real recordings, tuning offsets and key changes need independent evaluation.
