import { useEffect, useRef, useState } from 'react'
import { Headphones, Pause, Play, X } from 'lucide-react'
import { rate, startTrial, type Choice, type Trial } from './feedback'

type Side = 'a' | 'b'
type Props = { pair: string; volume: number; onClose: () => void }

export default function Comparison({ pair, volume, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const player = useRef<HTMLAudioElement | null>(null)
  const [trial, setTrial] = useState<Trial>()
  const [playing, setPlaying] = useState<Side>()
  const [heard, setHeard] = useState({ a: false, b: false })
  const [personal, setPersonal] = useState(false)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [saved, setSaved] = useState(false)
  const [level, setLevel] = useState(volume)

  useEffect(() => {
    dialog.current?.showModal()
    const task = new AbortController()
    const audio = new Audio()
    player.current = audio
    void startTrial(pair, task.signal)
      .then(setTrial)
      .catch(() => {
        if (!task.signal.aborted) setError('Could not prepare a comparison for this preview.')
      })
    return () => {
      task.abort()
      audio.onended = null
      audio.pause()
      audio.removeAttribute('src')
      audio.load()
      player.current = null
    }
  }, [pair])

  useEffect(() => {
    if (player.current) player.current.volume = level
  }, [level])

  function listen(side: Side) {
    const audio = player.current
    if (!audio || !trial) return
    audio.pause()
    setPlaying(undefined)
    if (side === playing) return
    setError('')
    audio.src = trial[side]
    audio.onended = () => {
      setPlaying(undefined)
      setHeard((prev) => ({ ...prev, [side]: true }))
    }
    setPlaying(side)
    audio.play().catch((e) => {
      if (e.name === 'AbortError') return
      setPlaying(undefined)
      setError('Playback unavailable. Reopen the comparison to retry.')
    })
  }

  async function respond(choice: Choice) {
    if (!trial || pending) return
    player.current?.pause()
    setPlaying(undefined)
    setPending(true)
    setError('')
    try {
      await rate(trial.id, choice, personal ? 'personal' : 'transition')
      setSaved(true)
    } catch {
      setError('Could not save this response. Check local storage and try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      className="sessions comparison panel"
      aria-labelledby="compare-title"
      onClose={onClose}
      onCancel={(e) => {
        if (pending) e.preventDefault()
      }}
    >
      <div className="row">
        <h2 id="compare-title" className="flex items-center gap-2">
          <Headphones /> Blind A/B
        </h2>
        <button
          disabled={pending}
          aria-label="Close comparison"
          onClick={() => dialog.current?.close()}
        >
          <X />
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {saved ? (
        <p role="status">Response saved locally. You can delete all ratings in Sessions.</p>
      ) : trial ? (
        <fieldset disabled={pending}>
          <p>Listen to each transition in full. Both use the same songs and matched loudness.</p>
          <div className="auditions">
            {(['a', 'b'] as const).map((side) => (
              <button
                key={side}
                className="secondary"
                onClick={() => listen(side)}
                aria-pressed={playing === side}
              >
                {playing === side ? <Pause /> : <Play />}
                {playing === side ? 'Stop' : heard[side] ? 'Replay' : 'Play'} {side.toUpperCase()}
              </button>
            ))}
          </div>
          <label className="row">
            Volume
            <input
              type="range"
              min="0"
              max="1"
              step=".01"
              value={level}
              aria-valuetext={Math.round(level * 100) + '%'}
              onChange={(e) => setLevel(+e.target.value)}
            />
          </label>
          <label className="personal">
            <input
              type="checkbox"
              checked={personal}
              onChange={(e) => setPersonal(e.target.checked)}
            />
            Rate my personal taste
          </label>
          <h3>{personal ? 'Which do you prefer?' : 'Which transition sounds more natural?'}</h3>
          <div className="choices">
            {(['a', 'b', 'tie', 'skip'] as const).map((choice, i) => (
              <button
                key={choice}
                disabled={choice !== 'skip' && !(heard.a && heard.b)}
                onClick={() => void respond(choice)}
              >
                {['A is better', 'B is better', 'Both are similar', 'Skip'][i]}
              </button>
            ))}
          </div>
          <p>
            Responses, including skips, stay on this computer with a random listener ID. Personal
            ratings are kept separate. Close without choosing to leave no rating.
          </p>
        </fieldset>
      ) : (
        !error && <p role="status">Preparing comparison…</p>
      )}
    </dialog>
  )
}
