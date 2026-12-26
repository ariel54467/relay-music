import { useEffect, useRef, useState } from 'react'
import { RotateCcw, SlidersHorizontal, X } from 'lucide-react'
import { defaultSettings, sameSettings, type Pair, type Settings } from './audio'
import BlendControls from './BlendControls'
import { Alternatives, MixDetails } from './MixDetails'

type Props = {
  pair: Pair
  defaults?: Settings
  analyzeList?: boolean
  onClose: () => void
  onApply: (settings: Settings) => void
}

export default function CueEditor({
  pair,
  defaults = defaultSettings,
  analyzeList,
  onClose,
  onApply,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState(pair.settings)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const { cues, tracks } = pair
  const updated = !sameSettings(draft, pair.settings)
  const autoDJ = draft.technique === 'auto_dj'
  const skipOut = autoDJ
    ? pair.plan.skipped_out
    : Math.max(0, cues.last_sound - (draft.end ?? tracks[0].duration))
  const skipIn = autoDJ ? pair.plan.skipped_in : Math.max(0, (draft.entry ?? 0) - cues.first_sound)
  const sameSearch = sameSettings({ ...draft, candidate: pair.settings.candidate }, pair.settings)
  function change(settings: Partial<Settings>) {
    setDraft({ ...draft, ...settings, candidate: null })
  }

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
      {analyzeList && (
        <p>Saving checks both neighboring blends and analyzes all listed tracks locally.</p>
      )}
      {pair.plan.score && <MixDetails pair={pair} />}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (updated) onApply(draft)
        }}
      >
        {!autoDJ &&
          (['end', 'entry'] as const).map((key, i) => {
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
                      change({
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
                    aria-valuetext={
                      draft[key] === null ? 'Auto' : draft[key].toFixed(2) + ' seconds'
                    }
                    onChange={(e) => change({ [key]: Number(e.target.value) })}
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
                    onClick={() => change({ [key]: null })}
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
                        onClick={() => change({ [key]: seconds })}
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
        <BlendControls
          value={draft}
          onChange={(value) =>
            change(value.technique === 'auto_dj' ? { ...value, end: null, entry: null } : value)
          }
        />
        {draft.adaptive &&
          (sameSearch ? (
            <Alternatives
              pair={pair}
              candidate={draft.candidate}
              select={(candidate) => setDraft({ ...draft, candidate })}
            />
          ) : (
            <p>Render to find alternatives at these settings.</p>
          ))}
        <p className="skip" role="status">
          {autoDJ && updated
            ? 'Render to see how much music Auto DJ skips.'
            : skipOut + skipIn > 0
              ? `Music skipped · ${skipOut.toFixed(2)}s from the ending · ${skipIn.toFixed(2)}s from the opening`
              : 'No music skipped'}
        </p>
        <div className="row">
          <button type="button" onClick={() => setDraft(defaults)}>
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
