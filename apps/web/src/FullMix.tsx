import { useEffect, useRef, useState } from 'react'
import { Download, Headphones, X } from 'lucide-react'
import { clock } from './audio'
import type { ExportedMix } from './playlist'

type Props = { mix: ExportedMix; volume: number; onClose: () => void }

export default function FullMix({ mix, volume, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const audio = useRef<HTMLAudioElement>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const player = audio.current!
    player.volume = volume
    dialog.current?.showModal()
    return () => player.pause()
  }, [volume])

  return (
    <dialog
      ref={dialog}
      className="sessions panel full-mix"
      aria-labelledby="mix-title"
      onClose={onClose}
    >
      <div className="row">
        <h2 id="mix-title" className="flex items-center gap-2">
          <Headphones /> Full mix
        </h2>
        <button aria-label="Close full mix" onClick={() => dialog.current?.close()}>
          <X />
        </button>
      </div>
      <p className="usage">{clock(mix.frames / 44100)} ? Stereo WAV · 44.1 kHz</p>
      <audio
        ref={audio}
        aria-label="Full mix"
        controls
        preload="metadata"
        src={mix.wav}
        onError={() => setError(true)}
      />
      {error && <p role="alert">Could not open the full mix. Check your local session.</p>}
      <div className="flex flex-wrap gap-2">
        <a className="secondary" href={mix.wav} download="Relay-mix.wav">
          <Download /> Full mix WAV
        </a>
        <a className="secondary" href={mix.cues} download="Relay-cues.json">
          <Download /> JSON cue sheet
        </a>
      </div>
    </dialog>
  )
}
