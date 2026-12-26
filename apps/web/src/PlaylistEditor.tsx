import { memo, useEffect, useRef, useState, type RefObject } from 'react'
import { ArrowDown, ArrowUp, Download, ListMusic, Sparkles, X } from 'lucide-react'
import {
  cancelJob,
  clock,
  ImportError,
  presetName,
  type FileResult,
  type Job,
  type Mode,
  type Pair,
} from './audio'
import {
  renderMix,
  type ExportedMix,
  focusTarget,
  move,
  planPlaylist,
  usedSources,
  type Playlist,
  type Selection,
} from './playlist'
import FullMix from './FullMix'
import PreviewControls from './PreviewControls'
import BlendControls from './BlendControls'

type Props = {
  volume: number
  initial: Playlist
  current?: Selection
  pair?: Pair
  media: RefObject<HTMLAudioElement | null>
  mode: Mode
  playing: boolean
  toggle: () => void
  onClose: () => void
  onSelect: (selection: Selection) => void
}

function PlaylistEditor({
  volume,
  initial,
  current,
  pair,
  media,
  mode,
  playing,
  toggle,
  onClose,
  onSelect,
}: Props) {
  const [mix, setMix] = useState<ExportedMix>()
  const [list, setList] = useState(initial)
  const dialog = useRef<HTMLDialogElement>(null)
  const controller = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const [job, setJob] = useState<Job<unknown>>()
  const [error, setError] = useState('')
  const [failures, setFailures] = useState<FileResult[]>([])
  const preview = useRef<(HTMLButtonElement | null)[]>([])
  useEffect(() => {
    dialog.current?.showModal()
    if (current?.list === initial) preview.current[current.index]?.focus()
    return () => controller.current?.abort()
  }, [initial, current])
  const { sources, entries, preserve, lockFirst, plan, before, analysis } = list
  const used = usedSources(list)
  const selected =
    current?.list.sources === sources
      ? current.list.entries.slice(current.index, current.index + 2)
      : null
  const progress = job?.files.length ? job.files : failures
  function change(next: Playlist) {
    setError('')
    setFailures([])
    setList({ ...next, plan: undefined, before: undefined })
  }
  async function analyze(exportAudio = false) {
    const task = new AbortController()
    controller.current = task
    setBusy(true)
    setFailures([])
    setError('')
    try {
      if (exportAudio) {
        media.current?.pause()
        const result = await renderMix(list, task.signal, setJob)
        if (result) setMix(result)
        else setError('Mix cancelled. The order is unchanged.')
        return
      }
      const result = await planPlaylist(list, task.signal, setJob)
      if (result) setList(result)
      else setError('Planning cancelled. The order is unchanged.')
    } catch (e) {
      if (!task.signal.aborted) {
        if (e instanceof ImportError) setFailures(e.results)
        setError(e instanceof Error ? e.message : 'Could not analyze the playlist.')
        if (!exportAudio) setList({ ...list, analysis: undefined })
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
      <p className="keyboard-tip">
        Use ↑ and ↓ on Preview, then Enter to load. Alt + ↑ or ↓ moves a track.
      </p>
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
      <details className="playlist-blend">
        <summary>Playlist blend · {presetName(list.blend)}</summary>
        <fieldset disabled={busy}>
          <BlendControls value={list.blend} onChange={(blend) => change({ ...list, blend })} />
        </fieldset>
      </details>
      {plan && Object.keys(plan.edits).length > 0 && (
        <p className="edit-warning">
          Changing order, locks or playlist blend clears individual cue edits.
        </p>
      )}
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
      {!busy && (
        <button
          className="secondary mb-2"
          disabled={unresolved > 0}
          onClick={() => void analyze(true)}
        >
          <Download /> Render full mix
        </button>
      )}
      {mix && <FullMix mix={mix} volume={volume} onClose={() => setMix(undefined)} />}
      {error && <p role="alert">{error}</p>}
      <div className="playlist-items">
        <fieldset disabled={busy} className="min-w-0">
          <ol>
            {entries.map((entry, i) => {
              const source = entry.source === null ? undefined : sources[entry.source]
              const name = source?.name ?? entry.name
              const adjacent = i + 1 < entries.length
              const edge = plan?.edges[i]
              const meta =
                entry.source === null
                  ? undefined
                  : analysis?.tracks[analysis.sources.indexOf(entry.source)]
              const file = entry.source === null ? undefined : progress[used.indexOf(entry.source)]
              const active = adjacent && selected?.[0] === entry && selected[1] === entries[i + 1]
              return (
                <li key={entry.id} className={active ? 'current-edge' : undefined}>
                  <div className="row">
                    <span className="micro">{String(i + 1).padStart(2, '0')}</span>
                    <div className="min-w-0 flex-1">
                      <h3 title={name}>{name}</h3>
                      {file ? (
                        <p className={file.error ? 'issue' : 'source-progress'}>
                          {file.error ?? file.status}
                        </p>
                      ) : meta ? (
                        <p>
                          {meta.bpm ? meta.bpm.toFixed(1) + ' BPM · ' : ''}
                          {clock(meta.duration)} · Ready
                        </p>
                      ) : source?.file ? (
                        <p>{(source.file.size / 1024 ** 2).toFixed(1)} MiB</p>
                      ) : (
                        source?.bpm && <p>{source.bpm} BPM</p>
                      )}
                      {meta?.warnings.map((warning) => (
                        <p className="issue" key={warning}>
                          {warning}
                        </p>
                      ))}
                      {edge && (
                        <p className="edge-score">
                          {plan?.edits[entry.id] && 'Edited · '}
                          {edge.method}
                          {edge.section_model ? ' · ML' : ''} ·{' '}
                          {edge.score.heuristic_out_of_100.toFixed(1)}/100
                          {edge.auto_dj &&
                            ' · End at ' +
                              edge.end.toFixed(1) +
                              's · Skip ' +
                              (edge.skipped_out + edge.skipped_in).toFixed(1) +
                              's'}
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
                            onClick={() => change(move(list, i, i + d))}
                          >
                            {d < 0 ? <ArrowUp /> : <ArrowDown />}
                          </button>
                        ))}
                      </div>
                    )}
                    {adjacent && (
                      <button
                        className="preview-pair"
                        ref={(el) => {
                          preview.current[i] = el
                        }}
                        aria-current={active ? 'true' : undefined}
                        onKeyDown={(e) => {
                          const target = focusTarget(e.key, i, entries.length - 1)
                          if (target === undefined) return
                          e.preventDefault()
                          if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
                            const next = move(list, i, i + (e.key === 'ArrowUp' ? -1 : 1))
                            if (next !== list) {
                              change(next)
                              requestAnimationFrame(() => preview.current[target]?.focus())
                            }
                          } else preview.current[target]?.focus()
                        }}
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
      </div>
      {pair && <PreviewControls {...{ pair, media, mode, playing, toggle }} />}
    </dialog>
  )
}

export default memo(PlaylistEditor)
