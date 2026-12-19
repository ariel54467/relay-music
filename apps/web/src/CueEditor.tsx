import { useEffect, useRef, useState } from 'react'
import { RotateCcw, SlidersHorizontal, X } from 'lucide-react'
import { defaultSettings, type Pair, type Settings } from './audio'

type Props = { pair: Pair; onClose: () => void; onApply: (settings: Settings) => void }

export default function CueEditor({ pair, onClose, onApply }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState(pair.settings)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const { cues, tracks } = pair
  const score = pair.plan.score
  const skipOut = Math.max(0, cues.last_sound - (draft.end ?? tracks[0].duration))
  const skipIn = Math.max(0, (draft.entry ?? 0) - cues.first_sound)
  const updated = (['end', 'entry', 'tolerance', 'fade'] as const).some(
    (k) => draft[k] !== pair.settings[k],
  )

  return (
    <dialog
      ref={dialog}
      className="sessions panel cues"
      aria-labelledby="cue-title"
      onClose={onClose}
    >
      <div className="row">
        <h2 id="cue-title" className="flex items-center gap-2">
          <SlidersHorizontal /> Edit cues
        </h2>
        <button aria-label="Close cue editor" onClick={() => dialog.current?.close()}>
          <X />
        </button>
      </div>
      <p>
        Adjust Smart mix in source seconds. Original cut and Fixed fade keep the natural boundaries.
      </p>
      {score && (
        <details className="cue-score">
          <summary>
            Heuristic score · {score.heuristic_out_of_100.toFixed(1)}/100 for the rendered mix
          </summary>
          <p>Each match runs from 0 to 1. Render your edits to update the score.</p>
          <dl>
            {Object.entries(score.components).map(([name, value]) => (
              <div key={name}>
                <dt>{name === 'phrase' ? 'Phrase alignment' : name}</dt>
                <dd>{value === null ? 'Unknown' : value.toFixed(2)}</dd>
              </div>
            ))}
          </dl>
          <p>
            Evidence coverage {Math.round(score.coverage * 100)}% · Skip multiplier ×
            {score.edit_factor.toFixed(2)}
          </p>
        </details>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (updated) onApply(draft)
        }}
      >
        {(['end', 'entry'] as const).map((key, i) => {
          const track = tracks[i]
          const options = i ? cues.entries : cues.ends
          const confidence = cues.confidence[i]
          const label = i ? 'Start incoming at' : 'End outgoing at'
          const min = i ? 0 : Math.max(track.duration - 30, 7.45)
          const max = i ? Math.min(track.duration - 7.45, 30) : track.duration
          return (
            <fieldset key={key}>
              <div className="row">
                <div className="min-w-0">
                  <h3 className={'color' + i} title={track.name}>
                    {track.name}
                  </h3>
                  <label htmlFor={'cue-' + key}>{label}</label>
                </div>
                <input
                  id={'cue-' + key}
                  type="number"
                  placeholder="Auto"
                  min={min}
                  max={max}
                  step="any"
                  value={draft[key] ?? ''}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      [key]: e.target.value === '' ? null : e.target.valueAsNumber,
                    })
                  }
                />
              </div>
              <div className={'cue-drag cue-' + key}>
                <input
                  type="range"
                  aria-label={i ? 'Start incoming (seconds)' : 'End outgoing (seconds)'}
                  min={min}
                  max={max}
                  step="0.01"
                  value={draft[key] ?? (i ? 0 : max)}
                  aria-valuetext={draft[key] === null ? 'Auto' : draft[key].toFixed(2) + ' seconds'}
                  onChange={(e) => setDraft({ ...draft, [key]: Number(e.target.value) })}
                />
                <div className="row">
                  <small>{min.toFixed(2)}s</small>
                  <small>{max.toFixed(2)}s</small>
                </div>
              </div>
              <div className="choices">
                <button
                  type="button"
                  aria-label={label + ' automatic'}
                  aria-pressed={draft[key] === null}
                  onClick={() => setDraft({ ...draft, [key]: null })}
                >
                  Auto
                </button>
                {options.slice(0, 4).map((time) => {
                  const seconds = Math.min(max, Math.max(min, +time.toFixed(3)))
                  return (
                    <button
                      key={time}
                      type="button"
                      aria-pressed={draft[key] === seconds}
                      onClick={() => setDraft({ ...draft, [key]: seconds })}
                    >
                      {seconds.toFixed(2)}s
                    </button>
                  )
                })}
              </div>
              <p>
                Confidence · tempo {Math.round(confidence.tempo * 100)}% · phase{' '}
                {Math.round(confidence.phase * 100)}% · bar {Math.round(confidence.bar * 100)}%
              </p>
              <p>
                {i ? 'Intro' : 'Outro'} key ·{' '}
                {confidence.key ? (
                  <>
                    {confidence.key}
                    {confidence.key_confidence < 0.4 && ' (tentative)'} · confidence{' '}
                    {confidence.key_confidence.toFixed(2)}
                  </>
                ) : (
                  'Uncertain'
                )}
              </p>
              {confidence.missing > 0 && <p>{confidence.missing} missing beat positions</p>}
              {confidence.ambiguous && <p>Possible half or double tempo</p>}
            </fieldset>
          )
        })}
        <div className="choices blend-mode" role="group" aria-label="Smart mix blend">
          <button
            type="button"
            aria-pressed={draft.fade === null}
            onClick={() => setDraft({ ...draft, fade: null })}
          >
            Auto blend
          </button>
          <button
            type="button"
            aria-pressed={draft.fade !== null}
            onClick={() => setDraft({ ...draft, fade: draft.fade ?? 3 })}
          >
            Native fade
          </button>
        </div>
        {draft.fade === null ? (
          <>
            <label className="row" htmlFor="tolerance">
              Tempo limit per track
              <b>±{+(draft.tolerance * 100).toFixed(1)}%</b>
            </label>
            <input
              id="tolerance"
              type="range"
              min="0"
              max="5"
              step="0.5"
              value={draft.tolerance * 100}
              onChange={(e) => setDraft({ ...draft, tolerance: +e.target.value / 100 })}
            />
          </>
        ) : (
          <>
            <label className="row" htmlFor="fade">
              Fade length
              <b>{draft.fade.toFixed(1)} s</b>
            </label>
            <input
              id="fade"
              type="range"
              min="0.5"
              max="6"
              step="0.1"
              value={draft.fade}
              onChange={(e) => setDraft({ ...draft, fade: Number(e.target.value) })}
            />
          </>
        )}
        <p className="skip" role="status">
          {skipOut + skipIn > 0
            ? `Music skipped · ${skipOut.toFixed(2)}s from the ending · ${skipIn.toFixed(2)}s from the opening`
            : 'No music skipped'}
        </p>
        <div className="row">
          <button type="button" onClick={() => setDraft(defaultSettings)}>
            <RotateCcw /> Reset cues
          </button>
          <button className="primary" type="submit" disabled={!updated}>
            Render preview
          </button>
        </div>
      </form>
    </dialog>
  )
}
