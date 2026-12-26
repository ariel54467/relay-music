# Auto DJ section model

Relay uses a local logistic regression to help rank plausible mid-song exits.
It scores arrangement changes. It cannot tell when a singer finishes a line
or whether a listener likes a blend. The planner handles timing, EQ and fades.
No listener ratings or imported recordings were used.

## Reproduce the experiment

From the project root with the locked Python environment, run

```powershell
.\.venv\Scripts\python.exe scripts/section_corpus.py
.\.venv\Scripts\python.exe scripts/train_sections.py
.\.venv\Scripts\python.exe scripts/audit_sections.py --refresh
```

The first script creates a local feature archive. The second writes a candidate
and evaluation to `.relay` and checks that JSON inference reproduces all 480
held-out scores within 1e-12. It leaves the installed model alone. The audit
uses the installed model, so to audit a replacement, review the evaluation,
copy `.relay/sections-candidate.json` to `apps/api/relay/audio/sections.json`
and rerun the audit. Restart Relay to load a replacement. When changing the
shipped model, bump the model and engine versions to invalidate cached plans.

## Experiment for sections-2

An initial 140-song training run used straight rhythms. On a swung test
family its boosted model found 27 of 48 changes, behind the rules at 31.
The old grid missed every true bar by over 500 ms in that set. We used
that result to revise the generator and beat analysis, then retired those
test songs. The final experiment uses separate seeds for each split.

* Training uses 220 songs (2000–2219), including 80 with varied swing.
  There are 1,760 candidates, 176 positive boundaries and 44 control songs.
* Development uses 40 songs (6000–6039). Select between logistic regression
  and 60 shallow boosted trees by first-place hits minus control alarms,
  then average precision. Logistic regression won 19 hits to 15.
* Evaluation uses 60 songs (7000–7059), with an extra harmonic layer and
  backbeat pattern. Each song supplies eight known bars, 12 through 19.
  An accent can occur away from the change. One in five songs has no change.
  Labels come from the synthesizer. All splits share a generator.

| Ranking | Exact first choice out of 48 | Average precision | Model alarms on 12 controls |
| --- | ---: | ---: | ---: |
| Rules | 18 | 0.5407 | n/a |
| Previous model + rules | 16 | 0.5733 | 0 |
| Logistic + rules | 26 | 0.6536 | 0 |
| Boosted + rules | 25 | 0.7004 | 0 |

First choice includes the phrase and position biases. Average precision
uses acoustic strength alone. An alarm means any model score at least 0.5
on a control. Relay can still choose a beat-aligned exit on these songs.
The detected grid had a bar within 500 ms of 44 of 48 changes.

A separate audit of 30 songs (8000–8029) runs the actual exit shortlist
on detected grids. With a 500 ms tolerance, the shipped model placed 12
of 24 changes first and 17 in the top three. Rules alone achieved 8 and
14 respectively. No shortlisted control scored 0.5 or higher on six
controls. This measures shortlist accuracy before pair compatibility or
render retries. The sample is small and synthetic. It cannot establish
performance on commercial music or perceived smoothness.

## Inference

The [classifier](../apps/api/relay/audio/boundary_model.py) compares one,
two and six seconds on each side of a candidate. At each scale it measures
changes in RMS level, spectral balance, pitch class, timbre, spectral
centroid and attack count. The 18 standardized inputs are clipped to five
standard deviations. Scores are uncalibrated on real music.

The model contributes 45% of acoustic strength and the two-window rule
contributes 55%. Beat support, neighboring edits, stretch limits and audio
checks remain independent. Missing evidence or an invalid model falls back
to rules. See `/api/health`, `section_model` and `section_score` in plans
and cue sheets. A null score means Relay had no prediction.
