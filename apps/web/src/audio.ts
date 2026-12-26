export const modes = { original: 'Original cut', fixed: 'Fixed fade', smart: 'Smart mix' } as const
export type Mode = keyof typeof modes
export type Clip = {
  bass_handoff?: number
  url: string
  duration: number
  start: number
  overlap: number
  peaks: number[][]
  beats: number[][]
}
export type Track = { name: string; duration: number; bpm: number | null; warnings: string[] }
export const techniques = {
  auto: 'Automatic',
  dj: 'Three-band DJ mix',
  auto_dj: 'Auto DJ · short edits',
  beat: 'Beat-matched crossfade',
  phrase: 'Phrase-aligned crossfade',
  bass: 'Bass swap',
  eq: 'Frequency-aware EQ',
  ambient: 'Ambient blend',
  native: 'Native-tempo fade',
  cut: 'Clean cut',
} as const
export type Technique = keyof typeof techniques
export type Bars = 2 | 4 | 8 | 16
export type Blend = {
  tolerance: number
  fade: number | null
  adaptive?: boolean
  bars?: Bars | null
  technique?: Technique
}
export type Settings = Blend & {
  end: number | null
  entry: number | null
  candidate?: string | null
}
const legacy = { adaptive: false, bars: null, technique: 'auto' } as const
export const presets = {
  Balanced: { ...legacy, tolerance: 0.03, fade: null },
  Gentle: { ...legacy, tolerance: 0.01, fade: null },
  'Native fade': { ...legacy, tolerance: 0.03, fade: 3 },
  Adaptive: { ...legacy, tolerance: 0.03, fade: null, adaptive: true },
  'Auto DJ': { ...legacy, tolerance: 0.03, fade: null, adaptive: true, technique: 'auto_dj' },
} satisfies Record<string, Blend>
export const defaultSettings: Settings = {
  ...presets.Balanced,
  end: null,
  entry: null,
  candidate: null,
}

export function presetName({ fade, tolerance, adaptive, technique }: Blend) {
  if (adaptive && technique === 'auto_dj') return 'Auto DJ'
  if (adaptive) return 'Adaptive'
  return (
    Object.entries(presets).find(
      ([, value]) =>
        !value.adaptive && value.fade === fade && (fade !== null || value.tolerance === tolerance),
    )?.[0] ?? 'Custom'
  )
}

export function synchronized(technique: Technique = 'auto') {
  return !['native', 'ambient', 'cut', 'auto_dj'].includes(technique)
}

export function withTechnique(value: Blend, technique: Technique): Blend {
  return {
    ...value,
    technique,
    bars: synchronized(technique) ? value.bars : null,
    fade: technique === 'native' ? (value.fade ?? 3) : null,
  }
}

// Omit engine-specific fields in requests using the legacy API.
export function blendRequest({
  adaptive,
  tolerance,
  fade,
  technique = 'auto',
  bars,
}: Blend): Blend {
  if (!adaptive) return { tolerance, fade }
  return {
    adaptive,
    tolerance,
    technique,
    fade: technique === 'native' ? fade : null,
    bars: synchronized(technique) ? (bars ?? null) : null,
  }
}

export function editRequest(settings: Settings): Settings {
  const { end, entry, candidate } = settings
  return {
    ...blendRequest(settings),
    end,
    entry,
    ...(settings.adaptive && candidate ? { candidate } : {}),
  }
}

export function sameSettings(a: Settings, b: Settings) {
  return JSON.stringify(editRequest(a)) === JSON.stringify(editRequest(b))
}

export type Confidence = {
  key: string | null
  key_confidence: number
  tempo: number
  phase: number
  bar: number
  missing: number
  ambiguous: boolean
}
export type Score = {
  heuristic_out_of_100: number
  components: Record<string, number | null>
  coverage: number
  edit_factor: number
  confidence?: Record<string, number>
  status?: Record<string, string>
  penalties?: Record<string, number>
  bands?: number[][]
  local_keys?: ({ name: string; confidence: number } | null)[]
}
export type Transition = {
  auto_dj?: boolean
  section_model?: string | null
  section_score?: number | null
  incoming_level_change_db?: number | null
  score: Score
  method: string
  reason: string
  tempo: number | null
  exit: number
  entry: number
  end: number
  skipped_out: number
  skipped_in: number
  rate_a: number
  rate_b: number
  overlap: number
  technique?: Technique | 'legacy'
  gain_envelope?: string
  eq?: { cutoff_hz?: number; high_hz?: number; depth_db?: number }
  bars?: Bars | null
  candidate_id?: string
  incoming_end?: number
  fallback_reason?: string | null
}
export type Pair = Record<Mode, Clip> & {
  demo: boolean
  tracks: Track[]
  settings: Settings
  cues: {
    ends: number[]
    entries: number[]
    first_sound: number
    last_sound: number
    confidence: Confidence[]
  }
  plan: Transition
  alternatives?: Transition[]
  comparison?: boolean
  quality?: {
    attempts: { candidate_id: string; reason: string }[]
    metrics: Record<string, number | null>
  }
}
export type Status = 'queued' | 'running' | 'cancelling' | 'cancelled' | 'ready' | 'failed'
export type FileResult = {
  name: string
  status: 'queued' | 'decoding' | 'analyzing' | 'ready' | 'failed' | 'cancelled' | 'skipped'
  error: string | null
  warnings: string[]
}
export type Job<T = Pair> = {
  id: string
  status: Status
  message: string
  files: FileResult[]
  result?: T
}
export type Session = {
  id: string
  kind: 'analysis' | 'plan' | 'preview' | 'export'
  status: Status
  names: string[]
  demo: boolean
  size_bytes: number
}
export type Library = {
  sessions: Session[]
  used_bytes: number
  reserved_bytes: number
  limit_bytes: number
}

export class ImportError extends Error {
  files: FileResult[]
  results: FileResult[]
  constructor(message: string, files: FileResult[] = []) {
    super(message)
    this.results = files
    this.files = files.filter((item) => item.error)
  }
}

async function checked(response: Response) {
  if (!response.ok) {
    // A proxy or stopped local server may return an HTML or empty error page.
    // Keep the HTTP status instead of surfacing a JSON parsing exception.
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail
    const files = Array.isArray(payload?.files) ? payload.files : []
    const fallback = `Request failed (HTTP ${response.status}). Try again or restart Relay.`
    throw new ImportError(typeof detail === 'string' ? detail : fallback, files)
  }
  return response
}

export async function getSessions(): Promise<Library> {
  return (await checked(await fetch('/api/sessions'))).json()
}

export async function removeSession(id: string) {
  await checked(await fetch('/api/sessions/' + id, { method: 'DELETE' }))
}

export async function cancelJob(id: string) {
  await checked(await fetch('/api/jobs/' + id, { method: 'DELETE' }))
}

export function clock(t: number) {
  const whole = Math.floor(Math.max(t, 0))
  return Math.floor(whole / 60) + ':' + String(whole % 60).padStart(2, '0')
}

export function relative(t: number) {
  return (t < -0.05 ? '−' : '+') + Math.abs(t).toFixed(1) + 's'
}

export function cueQuery(value: Settings, demo?: number[]) {
  const settings = editRequest(value)
  const params = new URLSearchParams()
  if (demo) {
    params.set('outgoing', String(demo[0]))
    params.set('incoming', String(demo[1]))
  }
  if (settings.tolerance !== defaultSettings.tolerance)
    params.set('tolerance', String(settings.tolerance))
  if (settings.fade != null) params.set('fade', String(settings.fade))
  if (settings.end !== null) params.set('end', String(settings.end))
  if (settings.entry !== null) params.set('entry', String(settings.entry))
  if (settings.adaptive) {
    params.set('adaptive', 'true')
    if (settings.bars) params.set('bars', String(settings.bars))
    if (settings.technique) params.set('technique', settings.technique)
    if (settings.candidate) params.set('candidate', settings.candidate)
  }
  return params.size ? '?' + params : ''
}

export async function loadPair(
  files: File[] | null,
  signal: AbortSignal,
  report: (job: Job) => void,
  settings = defaultSettings,
  demo?: number[],
  planned?: { id: string; index: number },
) {
  const url = planned
    ? '/api/v1/render/' + planned.id + '/' + planned.index
    : (files ? '/api/tracks' : '/api/demo') + cueQuery(settings, demo)
  return requestJob<Pair>(url, files ? { body: upload(files) } : {}, signal, report)
}

export function upload(files: File[]) {
  const body = new FormData()
  files.forEach((file) => body.append('files', file))
  return body
}

export async function requestJob<T>(
  url: string,
  options: RequestInit,
  signal: AbortSignal,
  report: (job: Job<T>) => void,
): Promise<(T & { id: string }) | null> {
  let response = await fetch(url, { ...options, method: 'POST', signal })
  while (true) {
    const job: Job<T> = await (await checked(response)).json()
    signal.throwIfAborted()
    if (job.status === 'failed') throw new ImportError(job.message, job.files)
    if (job.status === 'cancelled') return null
    if (job.result) return { ...job.result, id: job.id }
    report(job)
    await new Promise((resolve) => setTimeout(resolve, 450))
    response = await fetch('/api/jobs/' + job.id, { signal })
  }
}
