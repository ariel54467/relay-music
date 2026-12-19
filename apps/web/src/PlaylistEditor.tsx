import { useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, ListMusic, Sparkles, X } from 'lucide-react'
import { cancelJob, type Job } from './audio'
import { move, planPlaylist, type Playlist, type Selection } from './playlist'

type Props = {
  initial: Playlist
  onClose: () => void
  onSelect: (selection: Selection) => void
}

export default function PlaylistEditor({ initial, onClose, onSelect }: Props) {
  const [list, setList] = useState(initial)
  const dialog = useRef<HTMLDialogElement>(null)
  const controller = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const [job, setJob] = useState<Job<unknown>>()
  const [error, setError] = useState('')
  useEffect(() => {
    dialog.current?.showModal()
    return () => controller.current?.abort()
  }, [])
  const { sources, entries, preserve, lockFirst, plan, before } = list
  function change(next: Playlist) {
    setError('')
    setList({ ...next, plan: undefined, before: undefined })
  }
  async function analyze() {
    const task = new AbortController()
    controller.current = task
    setBusy(true)
    setError('')
    try {
      const result = await planPlaylist(list, task.signal, setJob)
      if (result) setList(result)
      else setError('Planning cancelled. The order is unchanged.')
    } catch (e) {
      if (!task.signal.aborted) {
        setError(e instanceof Error ? e.message : 'Could not analyze the playlist.')
        setList({ ...list, analysis: undefined })
      }
    } finally {
      setJob(undefined)
      setBusy(false)
    }
  }
  const unresolved = entries.filter((e) => e.source === null).length
  const excluded = sources.filter((_, i) => !entries.some((e) => e.source === i)).length

  return (
    <dialog
      ref={dialog}
      className="sessions panel playlist"
      aria-labelledby="playlist-title"
      onCancel={(e) => {
        if (busy) e.preventDefault()
      }}
      onClose={onClose}
    >
      <div className="row">
        <h2 id="playlist-title" className="flex items-center gap-2">
          <ListMusic /> Playlist order
        </h2>
        <button disabled={busy} aria-label="Close playlist" onClick={() => dialog.current?.close()}>
          <X />
        </button>
      </div>
      <p className="usage">
        {entries.length} tracks · {unresolved ? unresolved + ' unresolved' : 'Choose a transition'}
      </p>
      <p>Preview a track with the one below it. Scoring analyzes the whole list locally.</p>
      {excluded > 0 && <p>{excluded} selected files outside this order.</p>}
      <fieldset disabled={busy} className="locks">
        <label>
          <input
            type="checkbox"
            checked={preserve}
            onChange={() => change({ ...list, preserve: !preserve })}
          />{' '}
          Preserve order
        </label>
        <label>
          <input
            type="checkbox"
            checked={lockFirst}
            disabled={preserve}
            onChange={() => change({ ...list, lockFirst: !lockFirst })}
          />{' '}
          Lock first
        </label>
      </fieldset>
      <div className="planning row">
        {busy ? (
          <>
            <p role="status">{job?.message ?? 'Preparing analysis…'}</p>
            {job && (
              <button
                disabled={job.status === 'cancelling'}
                onClick={() => void cancelJob(job.id).catch((e) => setError(e.message))}
              >
                Cancel job
              </button>
            )}
          </>
        ) : plan ? (
          <>
            <div role="status">
              <strong>{plan.method === 'preserved' ? 'Current order' : 'Suggested order'}</strong>
              <p>
                {plan.method !== 'preserved' && plan.baseline.toFixed(1) + ' → '}
                {plan.total.toFixed(1)} / {100 * (entries.length - 1)} points
              </p>
              {plan.adjusted > 0 && <p>{plan.adjusted} shortened to fit neighboring blends.</p>}
            </div>
            {before && (
              <button onClick={() => change({ ...list, entries: before })}>
                {plan.method === 'preserved' ? 'Clear scores' : 'Undo order'}
              </button>
            )}
          </>
        ) : (
          <>
            <p>
              {preserve ? 'Clear Preserve order to reorder.' : 'Higher totals mean closer matches.'}
            </p>
            <button className="optimize" disabled={unresolved > 0} onClick={() => void analyze()}>
              <Sparkles />
              {preserve ? 'Score order' : 'Optimize order'}
            </button>
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <fieldset disabled={busy} className="min-w-0">
        <ol>
          {entries.map((entry, i) => {
            const source = entry.source === null ? undefined : sources[entry.source]
            const name = source?.name ?? entry.name
            const adjacent = i + 1 < entries.length
            const edge = plan?.edges[i]
            return (
              <li key={entry.id}>
                <div className="row">
                  <span className="micro">{String(i + 1).padStart(2, '0')}</span>
                  <div className="min-w-0 flex-1">
                    <h3 title={name}>{name}</h3>
                    {source?.bpm && <p>{source.bpm} BPM</p>}
                    {source?.file && <p>{(source.file.size / 1024 ** 2).toFixed(1)} MiB</p>}
                    {edge && (
                      <p className="edge-score">
                        {edge.method} · {edge.score.heuristic_out_of_100.toFixed(1)}/100
                      </p>
                    )}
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
                          change({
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
                          change({ ...list, entries: entries.filter((e) => e.id !== entry.id) })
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
      </fieldset>
    </dialog>
  )
}
