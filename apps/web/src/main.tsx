import { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import WaveSurfer from 'wavesurfer.js'
import {
  ArrowRight,
  AudioLines,
  Check,
  ChevronRight,
  Blend,
  CircleAlert,
  Download,
  HardDrive,
  Headphones,
  ListMusic,
  LoaderCircle,
  Monitor,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SlidersHorizontal,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react'
import {
  cancelJob,
  clock,
  relative,
  loadPair,
  defaultSettings,
  modes,
  ImportError,
  type FileResult,
  type Job,
  type Mode,
  type Pair,
  type Settings,
} from './audio'
import TrackPicker from './TrackPicker'
import Artwork from './Artwork'
import CueEditor from './CueEditor'
import Comparison from './Comparison'
import FullMix from './FullMix'
import PlaylistEditor from './PlaylistEditor'
import TransitionList from './TransitionList'
import {
  localPlaylist,
  manifest,
  planPlaylist,
  playlist,
  readSelection,
  renderMix,
  type ExportedMix,
  type Playlist,
  type Selection,
} from './playlist'
import Sessions from './Sessions'
import '@fontsource-variable/manrope'
import './style.css'

function Studio() {
  const [pair, setPair] = useState<Pair & { id: string }>()
  const [job, setJob] = useState<Job<unknown>>()
  const [sessions, setSessions] = useState(false)
  const [editing, setEditing] = useState(false)
  const [comparing, setComparing] = useState(false)
  const [exported, setExported] = useState<ExportedMix>()
  const [mixOpen, setMixOpen] = useState(false)
  const [previousAdaptive, setPreviousAdaptive] = useState<Settings>()
  const [draftList, setDraftList] = useState<Playlist>()
  const [selection, setSelection] = useState<Selection>()
  const [retryList, setRetryList] = useState<Playlist>()
  const sources = useRef<File[] | null>(null)
  const [failures, setFailures] = useState<FileResult[]>([])
  const [cancelling, setCancelling] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const [mode, setMode] = useState<Mode>('smart')
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [volume, setVolume] = useState(0.78)
  const lastVolume = useRef(0.78)

  function changeVolume(next: number) {
    if (next > 0) lastVolume.current = next
    setVolume(next)
  }
  const [message, setMessage] = useState('Preparing demo')
  const [error, setError] = useState('')
  const controller = useRef<AbortController | null>(null)
  const waves = useRef<HTMLDivElement>(null)
  const player = useRef<WaveSurfer | null>(null)
  const media = useRef<HTMLAudioElement>(null)
  const autoPlay = useRef(false)
  const clip = pair?.[mode]
  const plan = pair?.plan
  const smart = mode === 'smart'
  const busy = Boolean(message)
  const title = selection
    ? pair?.demo
      ? 'Cross town'
      : 'Local playlist'
    : !pair && !busy
      ? 'No tracks loaded'
      : pair?.demo === false
        ? 'Local pair'
        : 'Night drive'

  const load = useCallback(
    async (files: File[] | null, settings?: Settings, next?: Selection, compareFrom?: Settings) => {
      setCancelled(false)
      setFailures([])
      setRetryList(undefined)
      if (files && files.length !== 2) {
        setError('Choose exactly two audio files together.')
        return
      }
      controller.current?.abort()
      const task = new AbortController()
      controller.current = task
      media.current?.pause()
      autoPlay.current = false
      setMessage(files ? 'Importing tracks' : 'Preparing demo')
      setJob(undefined)
      setCancelling(false)
      setError('')
      try {
        const report = (progress: Job<unknown>) => {
          setMessage(progress.message)
          setJob(progress)
        }
        if (settings && next) {
          setMessage('Checking neighboring blends')
          const list = await planPlaylist(next.list, task.signal, report, {
            index: next.index,
            settings,
          })
          if (!list) {
            setCancelled(true)
            return
          }
          next = { list, index: next.index }
          setJob(undefined)
          setMessage('Rendering edited transition')
        }
        const selected = next
        const data = await loadPair(
          files,
          task.signal,
          report,
          settings ?? (next && { ...defaultSettings, ...next.list.blend }),
          selected && !files
            ? selected.list.entries
                .slice(selected.index, selected.index + 2)
                .map((e) => selected.list.sources[e.source!].demo!)
            : undefined,
          next?.list.plan ? { id: next.list.plan.id, index: next.index } : undefined,
        )
        if (task.signal.aborted) return
        if (!data) {
          if (!settings && next) setRetryList(next.list)
          setCancelled(true)
          return
        }
        if (!next || settings) setMode('smart')
        setPreviousAdaptive(compareFrom?.adaptive ? compareFrom : undefined)
        setExported((current) => (current?.planId === next?.list.plan?.id ? current : undefined))
        autoPlay.current = !!compareFrom
        setTime(0)
        sources.current = files
        setSelection(next)
        setPair(data)
      } catch (e) {
        if (!task.signal.aborted) {
          if (!settings && next) setRetryList(next.list)
          if (e instanceof ImportError) setFailures(e.files)
          setError(e instanceof Error ? e.message : 'Could not load the tracks.')
        }
      } finally {
        if (!task.signal.aborted) {
          setJob(undefined)
          setMessage('')
        }
      }
    },
    [],
  )

  const selectTransition = useCallback(
    (next: Selection) => {
      setDraftList(undefined)
      const chosen = next.list.entries
        .slice(next.index, next.index + 2)
        .map((e) => next.list.sources[e.source!])
      void load(chosen[0].file ? chosen.map((s) => s.file!) : null, undefined, next)
    },
    [load],
  )
  const closePlaylist = useCallback(() => setDraftList(undefined), [])

  async function openPlaylist(files?: File[]) {
    setRetryList(undefined)
    setFailures([])
    setError('')
    setMessage('Reading playlist')
    try {
      if (files) setDraftList(await readSelection(files))
      else {
        const response = await fetch('/api/demo/playlist')
        if (!response.ok) throw new Error('Restart the local server to load the five-track demo.')
        setDraftList(playlist(await response.json()))
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read playlist.')
    } finally {
      setMessage('')
    }
  }

  async function cancel() {
    if (!job) return
    const task = controller.current
    setCancelling(true)
    try {
      await cancelJob(job.id)
    } catch (e) {
      if (task === controller.current) {
        setError(e instanceof Error ? e.message : 'Could not cancel. Try again.')
        setCancelling(false)
      }
    }
  }

  async function fullMix() {
    if (busy || !pair || (!selection && !sources.current)) return
    media.current?.pause()
    autoPlay.current = false
    if (exported) {
      setMixOpen(true)
      return
    }
    const task = new AbortController()
    controller.current = task
    setMessage('Preparing full mix')
    setError('')
    setFailures([])
    setCancelled(false)
    setCancelling(false)
    try {
      const list = selection?.list ?? localPlaylist(sources.current!)
      const mix = await renderMix(
        list,
        task.signal,
        (progress) => {
          setJob(progress)
          setMessage(progress.message)
        },
        selection ? undefined : pair.settings,
      )
      if (task.signal.aborted) return
      if (!mix) setCancelled(true)
      else {
        setExported(mix)
        setMixOpen(true)
      }
    } catch (e) {
      if (!task.signal.aborted) {
        if (e instanceof ImportError) setFailures(e.files)
        setError(e instanceof Error ? e.message : 'Could not render the mix.')
      }
    } finally {
      if (!task.signal.aborted) {
        setJob(undefined)
        setMessage('')
      }
    }
  }

  useEffect(() => {
    void load(null)
    return () => controller.current?.abort()
  }, [load])

  const start = useCallback(() => {
    const audio = media.current
    if (!audio) return
    audio.play().catch((e) => {
      if (e.name !== 'AbortError') setError('Playback unavailable. Try reloading the pair.')
    })
  }, [])

  useEffect(() => {
    if (!waves.current || !media.current) return
    const audio = media.current
    audio.pause()
    if (!clip) {
      audio.removeAttribute('src')
      audio.load()
      return
    }
    audio.currentTime = 0
    const ws = WaveSurfer.create({
      container: waves.current,
      media: audio,
      url: clip.url,
      duration: clip.duration,
      peaks: clip.peaks.map((row) => row.map((p) => p / 1000)),
      height: 126,
      cursorWidth: 0,
      dragToSeek: true,
      hideScrollbar: true,
      splitChannels: ['#c3f761', '#b396ff'].map((color) => ({
        waveColor: color,
        progressColor: color,
        barWidth: 2,
        barGap: 1,
        barRadius: 1,
        normalize: true,
        barHeight: 0.75,
      })),
    })
    player.current = ws
    ws.on('ready', () => {
      if (autoPlay.current) {
        autoPlay.current = false
        start()
      }
    })
    ws.on('error', (e) => {
      if (e.name !== 'AbortError')
        setError('Could not load this preview. Reload the demo or import the pair again.')
    })
    ws.on('timeupdate', setTime)
    return () => {
      audio.pause()
      ws.destroy()
      player.current = null
    }
  }, [clip, start])

  useEffect(() => {
    if (media.current) media.current.volume = volume
  }, [volume])

  function choose(next: Mode) {
    if (!clip || busy) return
    media.current?.pause()
    setTime(0)
    if (next === mode) {
      player.current?.setTime(0)
      start()
    } else {
      autoPlay.current = true
      setMode(next)
    }
  }

  function switchEngine() {
    if (!pair || busy) return
    const { end, entry, tolerance, adaptive } = pair.settings
    const settings =
      !adaptive && previousAdaptive
        ? previousAdaptive
        : { ...defaultSettings, end, entry, tolerance, adaptive: !adaptive }
    void load(sources.current, settings, selection, pair.settings)
  }

  const toggle = useCallback(() => {
    if (!clip || busy) return
    if (media.current?.paused) start()
    else media.current?.pause()
  }, [clip, busy, start])

  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey ||
        e.shiftKey ||
        sessions ||
        editing ||
        comparing ||
        mixOpen ||
        draftList ||
        busy ||
        (e.target instanceof HTMLElement &&
          e.target.closest('dialog,button,input,a,select,textarea'))
      )
        return
      if (e.code === 'Space') {
        e.preventDefault()
        toggle()
      }
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault()
        player.current?.skip(e.key === 'ArrowLeft' ? -2 : 2)
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [toggle, sessions, editing, comparing, mixOpen, busy, draftList])

  return (
    <>
      <audio
        ref={media}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
      <header>
        <div className="shell flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="logo">
              <i />
              <i />
              <i />
              <i />
            </span>
            <strong className="brand">Relay</strong>
            <span className="tagline">Mix studio</span>
          </div>
          <div className="flex items-center gap-5">
            <span className="local flex items-center gap-2">
              <Monitor size={16} />
              Local only
            </span>
            <button
              className="library-button"
              aria-label="Local sessions"
              disabled={busy}
              onClick={() => {
                media.current?.pause()
                setSessions(true)
              }}
            >
              <HardDrive />
              <span>Sessions</span>
            </button>
            <TrackPicker
              busy={busy}
              onImport={(files) => {
                if (files.length > 2 || files.some(manifest)) void openPlaylist(files)
                else void load(files)
              }}
            />
          </div>
        </div>
      </header>
      {draftList && (
        <PlaylistEditor
          initial={draftList}
          volume={volume}
          onClose={closePlaylist}
          onSelect={selectTransition}
          current={selection}
          media={media}
          pair={pair}
          mode={mode}
          playing={playing}
          toggle={toggle}
        />
      )}
      {editing && pair && (
        <CueEditor
          pair={pair}
          defaults={selection && { ...defaultSettings, ...selection.list.blend }}
          analyzeList={!!selection && !selection.list.analysis}
          onClose={() => setEditing(false)}
          onApply={(settings) => {
            setEditing(false)
            void load(sources.current, settings, selection)
          }}
        />
      )}
      {comparing && pair && (
        <Comparison pair={pair.id} volume={volume} onClose={() => setComparing(false)} />
      )}
      {mixOpen && exported && (
        <FullMix mix={exported} volume={volume} onClose={() => setMixOpen(false)} />
      )}
      {sessions && (
        <Sessions
          current={pair?.id}
          onClose={() => setSessions(false)}
          onDelete={(deleted) => {
            if (
              deleted.id === exported?.id ||
              deleted.id === exported?.planId ||
              deleted.id === selection?.list.analysis?.id ||
              deleted.id === pair?.id
            )
              setExported(undefined)
            if (deleted.id === pair?.id) {
              sources.current = null
              setSelection(undefined)
              setPair(undefined)
              setTime(0)
            }
            if (
              selection &&
              (deleted.id === selection.list.analysis?.id || deleted.id === selection.list.plan?.id)
            ) {
              setSelection({
                ...selection,
                list: {
                  ...selection.list,
                  plan: undefined,
                  analysis: undefined,
                  before: undefined,
                },
              })
            }
            if (deleted.status === 'failed' || deleted.id === pair?.id) {
              setError('')
              setFailures([])
            }
            setCancelled(false)
          }}
        />
      )}
      <main className="shell">
        {(error || pair?.tracks.some((t) => t.warnings.length)) && (
          <div className="alert" role="alert">
            <CircleAlert />
            <div>
              {failures.length
                ? failures.map((f, i) => (
                    <div key={i}>
                      <strong>{f.name}</strong> · {f.error}
                    </div>
                  ))
                : error ||
                  pair?.tracks.map((t, i) =>
                    t.warnings.length ? (
                      <div key={i}>
                        <strong>{t.name}</strong> · {t.warnings.join(' ')}
                      </div>
                    ) : null,
                  )}
            </div>
            {failures.length ? (
              <button
                onClick={() => {
                  setFailures([])
                  setError('')
                }}
              >
                Dismiss
              </button>
            ) : (
              <button disabled={busy} onClick={() => void load(null)}>
                Reload demo
              </button>
            )}
          </div>
        )}
        <div className="workspace">
          <aside className={selection ? 'panel has-order' : 'panel'}>
            <div className="row">
              <h2 className="flex items-center gap-2">
                <ListMusic />
                Playlist
              </h2>
              <span className="micro">
                {selection
                  ? String(selection.list.entries.length).padStart(2, '0')
                  : pair
                    ? '02'
                    : '–'}{' '}
                TRACKS
              </span>
            </div>
            <div className="sleeve">
              {!selection && <Artwork />}
              <div>
                <span className="micro">
                  {!pair && !busy
                    ? 'PLAYLIST'
                    : pair?.demo === false
                      ? 'YOUR FILES'
                      : 'DEMO PLAYLIST'}
                </span>
                <h1>{title}</h1>
              </div>
            </div>
            <div className="queue">
              {pair?.tracks.map((t, i) => (
                <div className="track" key={i}>
                  <span className={'tile tile' + i}>
                    <AudioLines size={21} />
                  </span>
                  <div className="min-w-0">
                    <h3 title={t.name}>{t.name}</h3>
                    <p>
                      {t.bpm?.toFixed(1) ?? '—'} BPM &nbsp;·&nbsp; {clock(t.duration)}
                    </p>
                  </div>
                  <span className={'badge color' + i}>{i === 0 ? 'OUT' : 'IN'}</span>
                </div>
              ))}
              {!pair && (
                <p className="hint">Two original instrumentals, generated on this computer.</p>
              )}
            </div>
            {selection && (
              <TransitionList selection={selection} onSelect={selectTransition} busy={busy} />
            )}
            <div className="mt-auto pt-5">
              {(selection || (pair && !pair.demo)) && (
                <button
                  className="secondary w-full order-button"
                  disabled={busy}
                  onClick={() => void fullMix()}
                >
                  <Download /> {exported ? 'Open full mix' : 'Render full mix'}
                </button>
              )}
              {retryList && (
                <button
                  className="secondary w-full order-button"
                  disabled={busy}
                  onClick={() => setDraftList(retryList)}
                >
                  Retry playlist
                </button>
              )}
              <button
                className="secondary w-full order-button"
                disabled={busy}
                onClick={() => {
                  if (selection) setDraftList(selection.list)
                  else void openPlaylist()
                }}
              >
                <ListMusic />
                {selection
                  ? 'Playlist order · ' + (selection.index + 1) + ' → ' + (selection.index + 2)
                  : 'Five-track demo'}
              </button>
              <button className="secondary w-full" disabled={busy} onClick={() => void load(null)}>
                <RotateCcw />
                {pair?.demo ? 'Reset demo' : 'Load demo'}
              </button>
              <p className={'hint text-center' + (cancelled ? ' cancelled' : '')} role="status">
                {cancelled
                  ? pair
                    ? 'Job cancelled. Your previous pair is ready.'
                    : 'Job cancelled.'
                  : selection
                    ? 'Arrow keys to browse · Enter to load'
                    : 'Import audio with an optional M3U or M3U8.'}
              </p>
            </div>
          </aside>
          <section className="panel editor">
            <div className="row editor-heading">
              <h2>Transition editor</h2>
              <div className="modes">
                {(Object.keys(modes) as Mode[]).map((m) => (
                  <button
                    key={m}
                    aria-pressed={mode === m}
                    disabled={busy || !clip}
                    onClick={() => choose(m)}
                  >
                    {m === 'smart' ? <Sparkles /> : m === 'fixed' ? <Blend /> : <Play />}
                    {modes[m]}
                  </button>
                ))}
              </div>
            </div>
            {clip && pair && plan && (
              <div className="pair">
                <span title={pair.tracks[0].name}>{pair.tracks[0].name}</span>
                <ArrowRight />
                <span title={pair.tracks[1].name}>{pair.tracks[1].name}</span>
                <small className="ml-auto">{clock(clip.duration)} preview</small>
                <button
                  className="edit-cues"
                  disabled={busy || !pair.cues}
                  title={pair.cues ? 'Edit cues' : 'Restart the local server to enable cue edits.'}
                  onClick={() => {
                    media.current?.pause()
                    setEditing(true)
                  }}
                >
                  <SlidersHorizontal /> Edit cues
                </button>
              </div>
            )}
            <div className="timeline">
              {clip && (
                <>
                  <div className="ticks">
                    {Array.from({ length: 31 }, (_, i) => (i - 15) * Math.ceil(clip.duration / 7))
                      .filter((t) => Math.abs((t + clip.start) / clip.duration - 0.5) < 0.46)
                      .map((t) => (
                        <span
                          key={t}
                          style={{ left: ((t + clip.start) / clip.duration) * 100 + '%' }}
                        >
                          {t === 0 ? '0s' : relative(t)}
                        </span>
                      ))}
                  </div>
                  <div
                    className="shade"
                    style={{
                      left: (clip.start / clip.duration) * 100 + '%',
                      width: (clip.overlap / clip.duration) * 100 + '%',
                    }}
                  />
                  {clip.beats.map((beats, i) => (
                    <div className={'markers lane' + i} key={i}>
                      {beats.map((t, j) => (
                        <i key={j} style={{ left: (t / clip.duration) * 100 + '%' }} />
                      ))}
                    </div>
                  ))}
                  <div className="lane-label color0">OUT</div>
                  <div className="lane-label color1">IN</div>
                  <div
                    className="needle"
                    style={{ left: Math.min((time / clip.duration) * 100, 100) + '%' }}
                  />
                  <span
                    className="blend"
                    style={{ left: ((clip.start + clip.overlap / 2) / clip.duration) * 100 + '%' }}
                  >
                    {clip.overlap > 0 ? clip.overlap.toFixed(2) + 's blend' : 'Cut'}
                  </span>
                </>
              )}
              <div className="waves" ref={waves} />
              {busy ? (
                <div className="loading">
                  <div className="flex items-center gap-2" role="status">
                    <LoaderCircle className="animate-spin" />
                    {message}
                  </div>
                  {job && (
                    <>
                      <ul>
                        {job.files
                          .filter(
                            (file) =>
                              job.files.length <= 2 ||
                              ['decoding', 'analyzing'].includes(file.status),
                          )
                          .map((file, i) => (
                            <li className="row" key={i}>
                              <span title={file.name}>{file.name}</span>
                              <span>{file.status}</span>
                            </li>
                          ))}
                      </ul>
                      <button
                        className="secondary"
                        disabled={cancelling || job.status === 'cancelling'}
                        onClick={() => void cancel()}
                      >
                        {cancelling || job.status === 'cancelling' ? 'Cancelling…' : 'Cancel job'}
                      </button>
                    </>
                  )}
                </div>
              ) : (
                !clip && (
                  <div className="loading">
                    <p>Load the demo or import two tracks to begin.</p>
                  </div>
                )
              )}
            </div>
            {plan && clip && pair && (
              <>
                <div className="stats">
                  <div>
                    <span>Exit cue</span>
                    <b>
                      {(smart ? plan.exit : pair.tracks[0].duration - clip.overlap).toFixed(2)} s
                    </b>
                  </div>
                  <div>
                    <span>Entry cue</span>
                    <b>{(smart ? plan.entry : 0).toFixed(2)} s</b>
                  </div>
                  <div>
                    <span>Mix tempo</span>
                    <b>{smart && plan.tempo ? plan.tempo.toFixed(1) + ' BPM' : 'Native'}</b>
                  </div>
                  <div>
                    <span>Overlap</span>
                    <b>{clip.overlap.toFixed(2)} s</b>
                  </div>
                </div>
                <div className="reason">
                  <span className="check">
                    <Check size={15} />
                  </span>
                  <div>
                    <h3>{smart ? plan.method : modes[mode]}</h3>
                    <p>
                      {smart
                        ? plan.reason +
                          (plan.section_model ? ' ML helped rank the exits.' : '') +
                          (clip.bass_handoff != null
                            ? ' Bass change at ' +
                              (clip.start + clip.bass_handoff).toFixed(2) +
                              ' s.'
                            : '')
                        : mode === 'fixed'
                          ? 'Four-second crossfade at the natural ending and opening. Both tracks play at native tempo.'
                          : 'Natural ending followed by the full opening, with no overlap or tempo change.'}
                      {smart &&
                        plan.entry > plan.skipped_in + 0.005 &&
                        ' ' +
                          (plan.entry - plan.skipped_in).toFixed(2) +
                          's of opening silence removed.'}
                      {smart &&
                        pair.tracks[0].duration - plan.end - plan.skipped_out > 0.005 &&
                        ' ' +
                          (pair.tracks[0].duration - plan.end - plan.skipped_out).toFixed(2) +
                          's of ending silence removed.'}
                      {smart && plan.skipped_in + plan.skipped_out > 0 && (
                        <span className="skip">
                          Music skipped · {plan.skipped_out.toFixed(2)}s from the ending ·{' '}
                          {plan.skipped_in.toFixed(2)}s from the opening
                        </span>
                      )}
                    </p>
                  </div>
                </div>
                {smart && (
                  <div className="engine-switch">
                    <div>
                      <b>
                        {pair.settings.adaptive
                          ? 'Adaptive' +
                            (plan.bars ? ' · ' + plan.bars + ' bars' : ' · Native tempo')
                          : pair.settings.fade != null
                            ? 'Native fade'
                            : 'Legacy · 4-bar target'}
                      </b>
                      {pair.settings.adaptive && (
                        <small>
                          {plan.score.heuristic_out_of_100.toFixed(1)}/100 heuristic
                          {pair.quality?.attempts.length
                            ? ' · ' + pair.quality.attempts.length + ' rejected'
                            : ''}
                          {pair.alternatives?.length ? ' · Alternatives in Edit cues' : ''}
                        </small>
                      )}
                    </div>
                    {pair.settings.adaptive && pair.comparison && (
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() => {
                          media.current?.pause()
                          setComparing(true)
                        }}
                      >
                        <Headphones /> Blind A/B
                      </button>
                    )}
                    <button className="secondary" disabled={busy} onClick={switchEngine}>
                      {pair.settings.adaptive
                        ? 'Try legacy 4-bar'
                        : previousAdaptive
                          ? 'Restore adaptive'
                          : 'Try adaptive'}
                    </button>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      </main>
      <footer>
        <div className="shell transport">
          <div className="now flex items-center gap-3">
            <Headphones size={20} />
            <div>
              <h3>{modes[mode]}</h3>
              <p>
                {pair?.tracks[0].name}
                <ChevronRight />
                {pair?.tracks[1].name}
              </p>
            </div>
          </div>
          <div className="controls flex items-center">
            <button
              disabled={!clip || busy}
              aria-label="Restart preview"
              onClick={() => choose(mode)}
            >
              <SkipBack fill="currentColor" />
            </button>
            <button
              disabled={!clip || busy}
              className="play"
              onClick={toggle}
              title={playing ? 'Pause' : pair?.demo && !time ? 'Play demo' : 'Play'}
              aria-label={playing ? 'Pause' : pair?.demo && !time ? 'Play demo' : 'Play'}
            >
              {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
            </button>
            <span className="clock">{clock(time)}</span>
            <input
              type="range"
              min="0"
              max={clip?.duration || 0}
              step=".01"
              value={time}
              disabled={busy || !clip}
              aria-label="Seek"
              aria-valuetext={clock(time) + ' of ' + clock(clip?.duration || 0)}
              onChange={(e) => player.current?.setTime(+e.target.value)}
            />
            <span className="clock muted">{clock(clip?.duration || 0)}</span>
          </div>
          <div className="actions flex items-center justify-end gap-2">
            <button
              className="mute"
              onClick={() => changeVolume(volume ? 0 : lastVolume.current)}
              aria-label={volume ? 'Mute' : 'Unmute'}
            >
              {volume ? <Volume2 /> : <VolumeX />}
            </button>
            <input
              type="range"
              min="0"
              max="1"
              step=".01"
              value={volume}
              aria-label="Volume"
              aria-valuetext={Math.round(volume * 100) + '%'}
              onChange={(e) => changeVolume(+e.target.value)}
            />
            <a
              className="secondary"
              aria-disabled={!clip || busy}
              href={busy ? undefined : clip?.url}
              aria-label="Preview WAV"
              title="Download preview only"
              download={'Relay-' + mode + '.wav'}
            >
              <Download />
              <span className="hidden sm:inline">Preview</span> WAV
            </a>
          </div>
        </div>
      </footer>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<Studio />)
