export const modes = { original: 'Original cut', fixed: 'Fixed fade', smart: 'Smart mix' } as const
export type Mode = keyof typeof modes
export type Clip = {
  url: string
  duration: number
  start: number
  overlap: number
  peaks: number[][]
  beats: number[][]
}
export type Track = { name: string; duration: number; bpm: number | null; warnings: string[] }
export type Blend = { tolerance: number; fade: number | null }
export type Settings = Blend & { end: number | null; entry: number | null }
export const presets = {
  Balanced: { tolerance: 0.03, fade: null },
  Gentle: { tolerance: 0.01, fade: null },
  'Native fade': { tolerance: 0.03, fade: 3 },
} satisfies Record<string, Blend>
export const defaultSettings: Settings = { ...presets.Balanced, end: null, entry: null }

export function presetName({ fade, tolerance }: Blend) {
  return (
    Object.entries(presets).find(
      ([, value]) => value.fade === fade && (fade !== null || value.tolerance === tolerance),
    )?.[0] ?? 'Custom'
  )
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
  components: Record<'tempo' | 'harmony' | 'energy' | 'phrase' | 'timbre', number | null>
  coverage: number
  edit_factor: number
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
  plan: {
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
  kind: 'analysis' | 'plan' | 'preview'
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
    const { detail, files } = await response.json()
    throw new ImportError(typeof detail === 'string' ? detail : 'Check the selected files.', files)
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

export function cueQuery(settings: Settings, demo?: number[]) {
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
