# Three-band DJ mix

## Auto DJ short edits

Select **Auto DJ** in the pair or playlist controls, or send
`{"adaptive":true,"technique":"auto_dj"}`. The planner searches for a
supported downbeat or acoustic change between 50% and 80% of the outgoing
music. On recordings over 72 seconds, analysis includes a 72-second
window centered near 62% of the audible span. This adds analysis time.
The search favors changes in pitch content, level or frequency balance
near that center. It cannot tell whether a singer has finished a line.

### Choosing between exits and entries in 0.11

The [section model](section-model.md) ranks potential exits. Without a
steady grid, Relay first locates peaks of acoustic change. When the beat
tracker follows offbeat percussion, the analyzer checks for a stronger
clock in the bass. It requires repeated low-frequency attacks and a clear
four-beat accent. This follows [research on rhythmic streams and downbeats](https://archives.ismir.net/ismir2014/paper/000268.pdf).

Relay compares the natural opening with up to two early downbeats when
sync is possible. Each second skipped costs one percentage point.
[DJ cue-point research](https://arxiv.org/abs/2007.08411) highlights the
importance of a passage that can stand on its own after the blend.
Relay estimates the incoming level over two seconds before and after
the handoff. Drops beyond 6 dB cost up to 18 percentage points. Drops
over 24 dB fail the check. The thresholds are engineering choices.
The cue sheet records the estimate in `incoming_level_change_db` and the
measured stereo WAV change in `rendered_level_change_db`. A null value
means there was insufficient evidence.

Auto DJ now compares up to three exits against the incoming recording.
It checks level, spectrum and pitch content over two and six seconds on
each side. The weaker change limits the evidence. A three-frame median
on half-second RMS measurements suppresses single loud accents. Without
a reliable beat grid, both change estimates must reach 0.20. Shortlisted
exits are separated by at least two bars or four seconds at native tempo
without a grid. The **Alternative transition** menu shows their timestamps.

The [FMP guide to novelty segmentation](https://www.audiolabs-erlangen.de/resources/MIR/FMP/C4/C4S4_NoveltySegmentation.html)
explains how changes across neighboring passages can suggest boundaries.
[Research on automated Drum and Bass mixing](https://link.springer.com/article/10.1186/s13636-018-0134-8)
combines structural changes with downbeats. A [study of real DJ mixes](https://arxiv.org/pdf/2008.10267)
found that transition lengths often group around multiples of 32 beats.
These observations motivate preferences, not fixed rules for every genre.

Relay compares the opening and middle grids before projecting eight-bar
boundaries. Tempo disagreement must be under 0.2% and the cue within
0.08 bars of the projection. The pair score can lose up to 8% for a weak
change, 4% without eight-bar alignment and 3% for a two- or four-bar mix.
These are engineering choices. The planner keeps the existing stretch,
collision, skipped-time disclosure and neighboring track checks.

Tracks with under 30 seconds of music or insufficient evidence keep their
ending. An eligible incoming downbeat can skip up to four seconds when
the tempos fit. The overlap must start at least ten seconds into the
outgoing music. Normal tempo limits, neighboring transition checks and
render validation still apply. The last song plays to the end.

Auto DJ scores the shortened passages as intentional edits. The cue sheet
includes `auto_dj`, `skipped_out_seconds` and `skipped_in_seconds` alongside
the sample positions. The original and fixed previews use the full ending
and opening. Older playlists need fresh analysis before replanning.

## Full-length DJ mixes

Select **Adaptive → Three-band DJ mix** and leave duration on Automatic.
For the generated set, select **Five-track demo**, choose the technique
under **Playlist blend**, then **Optimize order** and render the full mix.
The API setting is `{"adaptive": true, "technique": "dj"}`.

## What informed the mix

[Native Instruments](https://blog.native-instruments.com/everything-you-need-to-know-to-start-djing/)
describes beat matching, phrasing and key compatibility. The
[automated Drum and Bass study](https://link.springer.com/article/10.1186/s13636-018-0134-8)
combines cue selection with timing and frequency-specific controls. Its
listener results concern that system and genre. Relay uses the principles
with its own thresholds and curves.

* The planner compares 2, 4, 8 and 16 bars using local evidence and the
  existing tempo limit. With no reliable match it can offer a six-second
  native blend if both retained passages have at least 13 seconds and
  spectral evidence. The renderer can retry a shorter fade or cut.
* [The renderer](../apps/api/relay/audio/dj.py) splits each stereo layer
  with forward-backward fourth-order Butterworth filters at 180 and
  2,500 Hz. Subtraction gives complementary mid and high bands. Treble
  enters first. The midrange crossover spans up to 70% of the overlap,
  narrowed to 32% at native tempos or with a harmony score below 0.5.
* On eight or more synchronized bars the renderer checks each bar boundary
  in the central half of the blend. It favors a decline in outgoing bass
  power or a rise in incoming bass power, penalizing distance from center.
  It defaults to halfway if the adjusted change is at most 3 dB. This
  measures changes in bass energy, not verse or chorus identity.
  The low end changes over the beat before the chosen downbeat. At native
  tempos the switch spans the middle 10% without assuming aligned beats.
* [Fink, Holters and Zölzer](https://www.dafx.de/paper-archive/2016/dafxpapers/16-DAFx-16_paper_07-PN.pdf)
  relate crossfade power to signal correlation. Each band here uses a
  shared stereo gain correction when the two signals reinforce each
  other. It preserves the intended sum of individual powers by removing
  the predicted positive cross term. It never boosts negative correlation.
  One estimate per band avoids tracking every drum hit.

## Checking the result

The Smart mix shows the bass change on the preview clock. The API field
`smart.bass_handoff` is seconds from the overlap start. In the full cue
sheet, `bass_handoff_frame` counts frames from the beginning of the WAV.
The native marker indicates the midpoint, the synchronized marker the
incoming downbeat. Other techniques omit the preview field and use a
null cue-sheet marker.

### Auto DJ with sections-2

The generated short set runs 148.381 seconds at 44.1 kHz. All four
transitions passed on the first attempt. The peak was 0.88998.
Level change compares the final two seconds of overlap to the next
two seconds of the exported stereo WAV.

| Transition | Overlap | Timing | Level change |
| --- | ---: | --- | ---: |
| Low Tide → Afterglow | 6.00 s | Native | −0.02 dB |
| Afterglow → Nightfall | 15.87 s | 8 bars | +0.15 dB |
| Nightfall → Overpass | 6.00 s | Native | −0.52 dB |
| Overpass → Streetlights | 13.67 s | 8 bars | +2.44 dB |

The last blend rose more than the predicted −0.24 dB. The estimate
only considers the incoming source. The delivered measurement includes
both songs, EQ, stretching and gain changes.

### Earlier full-length DJ benchmark

The generated five-track export at 44.1 kHz lasted 181.102 seconds with
a 0.88998 sample peak. All four first choices passed render validation.

| Transition | Overlap | Timing |
| --- | ---: | --- |
| Low Tide → Afterglow | 6.00 s | Native |
| Afterglow → Nightfall | 15.87 s | 8 bars |
| Nightfall → Overpass | 6.00 s | Native |
| Overpass → Streetlights | 27.33 s | 16 bars |

The delivered stereo test places each song in a different channel and
measures tones at 50, 500 and 6,000 Hz. During the native handoff the
treble from both songs reaches about 71% of its solo amplitude while
the low and middle bands switch independently. An identical-source test
checks for gain swell. See the [percussion benchmark](render-validation.md)
for timing. The tests use generated material. They cannot establish
preference, separate vocals or guarantee that unrelated rhythms work together.
