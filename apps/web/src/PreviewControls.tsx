import { useEffect, useState, type RefObject } from 'react'
import { Pause, Play } from 'lucide-react'
import { clock, type Pair, type Mode } from './audio'

type Props = {
  media: RefObject<HTMLAudioElement | null>
  pair: Pair
  mode: Mode
  playing: boolean
  toggle: () => void
}

export default function PreviewControls({ media, pair, mode, playing, toggle }: Props) {
  const [time, setTime] = useState(() => media.current?.currentTime ?? 0)
  useEffect(() => {
    const audio = media.current
    if (!audio) return
    const update = () => setTime(audio.currentTime)
    audio.addEventListener('timeupdate', update)
    return () => audio.removeEventListener('timeupdate', update)
  }, [media])
  const duration = pair[mode].duration
  const label = pair.tracks.map((track) => track.name).join(' → ')
  return (
    <div className="preview-controls" role="group" aria-label="Current preview">
      <button
        className="play"
        onClick={toggle}
        aria-label={playing ? 'Pause preview' : 'Play preview'}
      >
        {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
      </button>
      <div className="min-w-0 flex-1">
        <h3 title={label}>{label}</h3>
        <div className="row">
          <input
            type="range"
            aria-label="Seek current preview"
            min="0"
            max={duration}
            step="0.01"
            value={time}
            onChange={(e) => {
              if (media.current) media.current.currentTime = Number(e.target.value)
              setTime(Number(e.target.value))
            }}
          />
          <small className="clock">
            {clock(time)} / {clock(duration)}
          </small>
        </div>
      </div>
    </div>
  )
}
