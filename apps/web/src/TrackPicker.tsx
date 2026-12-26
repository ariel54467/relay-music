import { useRef, useState } from 'react'
import { Plus, Upload, X } from 'lucide-react'
import { manifest } from './playlist'

type Props = {
  busy: boolean
  onImport: (files: File[]) => void
}

export default function TrackPicker({ busy, onImport }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const [files, setFiles] = useState<File[]>([])
  const [checked, setChecked] = useState<File[]>([])
  const [notice, setNotice] = useState('')
  const playlists = checked.filter(manifest)
  const count = checked.length - playlists.length
  const pair = count === 2 && !playlists.length
  const hint =
    playlists.length > 1
      ? 'Choose only one playlist.'
      : count > 200
        ? 'Choose up to 200 tracks.'
        : playlists.length
          ? count
            ? ''
            : 'Add audio for the playlist.'
          : count < 2
            ? count
              ? 'Choose one more track.'
              : 'Choose at least two tracks.'
            : ''

  function add(batch: File[]) {
    const next = [...files]
    for (const file of batch) {
      if (
        !next.some(
          (f) =>
            f.name === file.name && f.size === file.size && f.lastModified === file.lastModified,
        )
      )
        next.push(file)
    }
    const added = next.slice(files.length)
    setNotice(added.length < batch.length ? 'Already listed files were skipped.' : '')
    setFiles(next)
    setChecked([...checked, ...added])
  }

  return (
    <>
      <button className="primary" disabled={busy} onClick={() => dialog.current?.showModal()}>
        <Upload /> Import tracks
      </button>
      <dialog ref={dialog} className="sessions panel track-picker" aria-labelledby="import-title">
        <div className="row">
          <h2 id="import-title">Import tracks</h2>
          <button aria-label="Close import" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </div>
        <p>
          Add songs one at a time or in batches. Check them in playback order. Your list stays here
          until you refresh.
        </p>
        <div className="row mt-3">
          <button className="secondary" onClick={() => picker.current?.click()}>
            <Plus /> Add files
          </button>
          <input
            hidden
            ref={picker}
            multiple
            type="file"
            accept=".mp3,.flac,.wav,.m3u,.m3u8"
            aria-label="Choose tracks and an optional playlist"
            onChange={(e) => {
              add(Array.from(e.target.files ?? []))
              e.target.value = ''
            }}
          />
          {files.length > 0 && (
            <button onClick={() => setChecked(checked.length ? [] : files)}>
              {checked.length ? 'Deselect all' : 'Select all'}
            </button>
          )}
        </div>
        {notice && <p role="status">{notice}</p>}
        {files.length === 0 ? (
          <p className="my-5">MP3, FLAC or WAV · Optional M3U or M3U8 playlist</p>
        ) : (
          <ul>
            {files.map((file, i) => {
              const index = checked.indexOf(file)
              return (
                <li key={i}>
                  <label>
                    <input
                      type="checkbox"
                      aria-label={file.name}
                      checked={index >= 0}
                      onChange={() =>
                        setChecked(
                          index < 0 ? [...checked, file] : checked.filter((f) => f !== file),
                        )
                      }
                    />
                    <span className="truncate" title={file.name}>
                      {file.name}
                      <small className="block">
                        {manifest(file) ? 'Playlist' : (file.size / 1024 ** 2).toFixed(1) + ' MiB'}
                      </small>
                    </span>
                    {index >= 0 && !playlists.length && <span className="micro">{index + 1}</span>}
                  </label>
                  <button
                    aria-label={'Remove ' + file.name}
                    onClick={() => {
                      setFiles(files.filter((f) => f !== file))
                      setChecked(checked.filter((f) => f !== file))
                      setNotice('')
                    }}
                  >
                    <X />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
        <div className="row pt-3 border-t border-[var(--edge)]">
          <div aria-live="polite">
            <strong>
              {count} of {files.filter((f) => !manifest(f)).length} tracks selected
            </strong>
            <p>{hint || (playlists.length ? 'Using playlist order' : 'Using checked order')}</p>
          </div>
          <button
            className="primary"
            disabled={busy || !!hint}
            onClick={() => {
              dialog.current?.close()
              setNotice('')
              onImport(checked)
            }}
          >
            {pair ? 'Load pair' : 'Open playlist'}
          </button>
        </div>
      </dialog>
    </>
  )
}
