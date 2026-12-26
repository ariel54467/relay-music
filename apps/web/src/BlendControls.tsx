import {
  presetName,
  presets,
  synchronized,
  techniques,
  withTechnique,
  type Bars,
  type Blend,
  type Technique,
} from './audio'

type Props = { value: Blend; onChange: (settings: Blend) => void }

export default function BlendControls({ value, onChange }: Props) {
  const active = presetName(value)
  const sync = synchronized(value.technique)
  const native = value.adaptive ? value.technique === 'native' : value.fade !== null
  return (
    <div className="blend-settings">
      <div className="choices blend-mode" role="group" aria-label="Smart mix blend">
        {Object.entries(presets).map(([name, settings]) => (
          <button
            type="button"
            key={name}
            aria-pressed={active === name}
            onClick={() => onChange(settings)}
          >
            {name}
          </button>
        ))}
        {active === 'Custom' && <small>Custom</small>}
      </div>
      {value.adaptive && (
        <div className="adaptive-options">
          <label>
            Technique
            <select
              value={value.technique ?? 'auto'}
              onChange={(e) => onChange(withTechnique(value, e.target.value as Technique))}
            >
              {Object.entries(techniques).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {sync && (
            <label>
              Duration
              <select
                value={value.bars ?? ''}
                onChange={(e) =>
                  onChange({
                    ...value,
                    bars: e.target.value ? (Number(e.target.value) as Bars) : null,
                  })
                }
              >
                <option value="">Automatic</option>
                {[2, 4, 8, 16].map((n) => (
                  <option key={n} value={n}>
                    {n} bars
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      {value.technique === 'auto_dj' && (
        <p>
          Auto DJ can skip the last 20–50% of a song and up to 4 seconds of the next opening. It
          keeps the ending if no suitable middle cue is found. Source files stay unchanged. An
          experimental model trained on generated music helps rank section changes locally.
        </p>
      )}
      {value.adaptive && value.technique === 'dj' && !value.bars ? (
        <p>Mix on the beat when possible. Otherwise, blend three bands at native tempos.</p>
      ) : (
        value.adaptive &&
        sync && <p>Unreliable beats or insufficient audio can require a shorter blend or a cut.</p>
      )}
      {value.adaptive && value.technique === 'ambient' && (
        <p>Blend at native tempo with an automatic duration.</p>
      )}
      {(!value.adaptive || sync || native || value.technique === 'auto_dj') && (
        <label className="row">
          {native ? 'Fade length' : 'Tempo limit per track'}
          <b>
            {native
              ? (value.fade ?? 3).toFixed(1) + ' s'
              : '±' + +(value.tolerance * 100).toFixed(1) + '%'}
          </b>
          <input
            type="range"
            min={native ? 0.5 : 0}
            max={native ? 6 : 5}
            step={native ? 0.1 : 0.5}
            value={native ? (value.fade ?? 3) : value.tolerance * 100}
            aria-valuetext={
              native ? (value.fade ?? 3) + ' seconds' : value.tolerance * 100 + ' percent'
            }
            onChange={(e) => {
              const n = Number(e.target.value)
              onChange(native ? { ...value, fade: n } : { ...value, tolerance: n / 100 })
            }}
          />
        </label>
      )}
    </div>
  )
}
