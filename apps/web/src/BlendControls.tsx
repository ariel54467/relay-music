import { presetName, presets, type Blend } from './audio'

type Props = { value: Blend; onChange: (settings: Blend) => void }

export default function BlendControls({ value, onChange }: Props) {
  const active = presetName(value)
  const native = value.fade !== null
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
      <label className="row">
        {native ? 'Fade length' : 'Tempo limit per track'}
        <b>
          {native ? value.fade!.toFixed(1) + ' s' : '±' + +(value.tolerance * 100).toFixed(1) + '%'}
        </b>
        <input
          type="range"
          min={native ? 0.5 : 0}
          max={native ? 6 : 5}
          step={native ? 0.1 : 0.5}
          value={value.fade ?? value.tolerance * 100}
          aria-valuetext={native ? value.fade + ' seconds' : value.tolerance * 100 + ' percent'}
          onChange={(e) => {
            const n = Number(e.target.value)
            onChange(native ? { ...value, fade: n } : { ...value, tolerance: n / 100 })
          }}
        />
      </label>
    </div>
  )
}
