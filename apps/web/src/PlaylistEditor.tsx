import { useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, ListMusic, X } from 'lucide-react'
import { move, type Playlist, type Selection } from './playlist'

type Props = {
  initial: Playlist
  onClose: () => void
  onSelect: (selection: Selection) => void
}

export default function PlaylistEditor({ initial, onClose, onSelect }: Props) {
  const [list, setList] = useState(initial)
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const { sources, entries, preserve, lockFirst } = list
  const unresolved = entries.filter((e) => e.source === null).length
  const excluded = sources.filter((_, i) => !entries.some((e) => e.source === i)).length

  return (
    <dialog
      ref={dialog}
      className="sessions panel playlist"
      aria-labelledby="playlist-title"
      onClose={onClose}
    >
      <div className="row">
        <h2 id="playlist-title" className="flex items-center gap-2">
          <ListMusic /> Playlist order
        </h2>
        <button aria-label="Close playlist" onClick={() => dialog.current?.close()}>
          <X />
        </button>
      </div>
      <p className="usage">
        {entries.length} tracks · {unresolved ? unresolved + ' unresolved' : 'Choose a transition'}
      </p>
      <p>
        Preview a track with the one below it. Only that pair is analyzed. Changes apply when you
        preview.
      </p>
      {excluded > 0 && <p>{excluded} selected files outside this order.</p>}
      <div className="locks">
        <label>
          <input
            type="checkbox"
            checked={preserve}
            onChange={() => setList({ ...list, preserve: !preserve })}
          />{' '}
          Preserve order
        </label>
        <label>
          <input
            type="checkbox"
            checked={lockFirst}
            disabled={preserve}
            onChange={() => setList({ ...list, lockFirst: !lockFirst })}
          />{' '}
          Lock first
        </label>
      </div>
      <ol>
        {entries.map((entry, i) => {
          const source = entry.source === null ? undefined : sources[entry.source]
          const name = source?.name ?? entry.name
          const adjacent = i + 1 < entries.length
          return (
            <li key={entry.id}>
              <div className="row">
                <span className="micro">{String(i + 1).padStart(2, '0')}</span>
                <div className="min-w-0 flex-1">
                  <h3 title={name}>{name}</h3>
                  {source?.bpm && <p>{source.bpm} BPM</p>}
                  {source?.file && <p>{(source.file.size / 1024 ** 2).toFixed(1)} MiB</p>}
                </div>
                {!preserve && (
                  <div className="flex">
                    {[-1, 1].map((d) => (
                      <button
                        key={d}
                        aria-label={'Move track ' + (i + 1) + (d < 0 ? ' up' : ' down')}
                        disabled={move(list, i, i + d) === list}
                        onClick={() => setList(move(list, i, i + d))}
                      >
                        {d < 0 ? <ArrowUp /> : <ArrowDown />}
                      </button>
                    ))}
                  </div>
                )}
                {adjacent && (
                  <button
                    className="preview-pair"
                    aria-label={'Preview tracks ' + (i + 1) + ' and ' + (i + 2)}
                    disabled={unresolved > 0}
                    onClick={() => onSelect({ list, index: i })}
                  >
                    Preview
                  </button>
                )}
              </div>
              {entry.issue && (
                <div className="resolve">
                  <p>
                    {source
                      ? 'Using your selection for ' + entry.name
                      : entry.issue === 'remote'
                        ? 'Remote paths are blocked.'
                        : entry.issue === 'ambiguous'
                          ? 'Multiple files match ' + entry.name
                          : 'Missing file · ' + entry.name}
                  </p>
                  <div className="row">
                    <select
                      aria-label={'Match track ' + (i + 1)}
                      value={entry.source ?? ''}
                      onChange={(e) => {
                        const value = e.target.value
                        setList({
                          ...list,
                          entries: entries.map((item) =>
                            item.id === entry.id
                              ? { ...item, source: value === '' ? null : Number(value) }
                              : item,
                          ),
                        })
                      }}
                    >
                      <option value="">Choose local file</option>
                      {sources.map((s, j) => (
                        <option key={j} value={j}>
                          #{j + 1} · {s.name} · {s.file?.size} bytes
                        </option>
                      ))}
                    </select>
                    <button
                      disabled={entries.length <= 2}
                      onClick={() =>
                        setList({ ...list, entries: entries.filter((e) => e.id !== entry.id) })
                      }
                    >
                      Skip
                    </button>
                  </div>
                </div>
              )}
            </li>
          )
        })}
      </ol>
    </dialog>
  )
}
