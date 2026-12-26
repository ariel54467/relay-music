# Adaptive transition scores

These are experimental engineering weights. No listener preferences have been
collected to validate them. Pass an `AdaptiveWeights` instance to
[`ranked`](../apps/api/relay/planning/adaptive.py) or
[`evaluate`](../apps/api/relay/planning/adaptive_score.py) in Python. Weights
must be finite and nonnegative, with a positive total.

## Evidence per candidate

Relay keeps the legacy 30-second fit. Adaptive analysis uses up to 72 seconds
at each end, enough for 64 beats at the slower end of the accepted tempo
range. It retains beat timestamps supported by tracker observations as well as
the fitted 4/4 grid. The two source windows run from exit to end and from
entry to the end of the incoming overlap. A cut uses one second on either
side. Analysis uses the mono copy. Stereo playback remains at 44.1 kHz.

The analyzer pools existing spectra and attacks in half-second bins. It
weights partial bins by their intersection with the requested interval and
compares trajectories on a common fraction of elapsed overlap time. This
resolution can blur fast changes. Summaries outside the measured interval
stay unknown. Each source caches up to 48 window summaries in memory and the
scorer reuses up to 16 recent pair comparisons across processing choices.

| Component | Weight | Evidence |
| --- | ---: | --- |
| Rhythm | 20% | Tempo agreement after rate changes, with beat support for synchronized overlaps. Local periods come from observed positions with a correction for missing hits. Fewer than five observations reduce confidence in the wider tempo estimate. |
| Phrase | 20% | Supported bar alignment with additional credit for acoustic changes at both blend edges. A smoothstep envelope can earn a larger contribution where these changes occur. |
| Vocal | 15% | One minus the mean simultaneous activity from confident annotations. No automatic detector is installed. |
| Harmony | 15% | 55% [key relationship](scoring.md) and 45% time-aligned common pitch mass discounted by semitone and tritone competition. This is a chord compatibility proxy. |
| Energy | 10% | Exponential decay with mean absolute RMS trajectory differences in dB divided by six and the log₂ ratio of one plus attack density. Attacks are a proxy for percussive activity. |
| Frequency | 8% | Shared energy below 150 Hz and at 150–300 Hz reduces the score. Bass, EQ and low-attack linear blends receive estimated reductions in the affected bands. The display groups source power below 150 Hz, 150 Hz–2.5 kHz and above 2.5 kHz. |
| Timbre | 5% | Spectral centroid and MFCC distances as in the [legacy score](scoring.md), measured on the selected bins. |
| Loudness | 4% | Mean level difference across rolling groups of six bins, derived from 400 ms K-weighted mono blocks. Shorter overlaps use the available interval at lower confidence. |
| Emotion | 3% | Similarity of optional, independently supplied normalized annotations. No automatic detector is installed. |

The local key estimator gives greater weight to bins with energy at
300 Hz–2.5 kHz. It abstains below a mean 2% share to avoid inferring keys
from sparse drums and bass. At each internal blend edge the novelty estimate
compares two seconds before and after using level, band distribution and
chroma. The lower of the two estimates must reach 0.50 to offer phrase
alignment. Changes in instrumentation can mimic phrase boundaries. These
measurements do not identify verses, choruses or vocals.

## Interpretation and limits

Measured components contribute their match multiplied by confidence and
weight. Confidence reflects signal coverage, rhythmic stability, key fit or
annotation support. Values below 0.60 are flagged as low. Missing evidence
contributes zero. Coverage divides observed weight by applicable weight.
Inapplicable components such as simultaneous vocals at a cut are excluded
from coverage. The score uses the full configured weight total as its
denominator so omitting evidence cannot inflate a candidate's score.

Multiply the resulting mean by 100, then by each retained fraction.
The skipped-content multiplier is exp(−skipped musical seconds / 20).
The stretch penalty is 40 times the square of the larger fractional rate
change, capped at one. Bass swapping costs 2.5%, EQ 1.2% and smoothstep or
linear gain shaping 0.5%. There is no duration bonus.

Safety decisions remain separate. For example, at least half a second of
joint vocal activity product ≥0.64 at confidence ≥0.80 on both inputs
rules out an overlap even with zero vocal weight. Only synthetic annotations
exercise this path in [tests](../tests/planning/test_local_windows.py).
Ordinary imports have unknown vocal and emotion scores. Silent or missing
data cannot establish an instrumental region. The score estimates suitability
before rendering. It cannot establish that processing succeeded or that
listeners prefer the result.
