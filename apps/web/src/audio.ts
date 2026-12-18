export type Mode = 'smart' | 'original'
export type Clip = {
  url: string
  duration: number
  start: number
  overlap: number
  peaks: number[][]
  beats: number[][]
}
export type Track = { name: string; duration: number; bpm: number | null; warnings: string[] }
export type Pair = Record<Mode, Clip> & {
  demo: boolean
  tracks: Track[]
  plan: {
    method: string
    reason: string
    tempo: number | null
    exit: number
    entry: number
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
export type Job = {
  id: string
  status: Status
  message: string
  files: FileResult[]
  result?: Pair
}
export type Session = {
  id: string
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
  constructor(message: string, files: FileResult[] = []) {
    super(message)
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

export async function loadPair(
  files: File[] | null,
  signal: AbortSignal,
  report: (job: Job) => void,
) {
  const body = new FormData()
  files?.forEach((file) => body.append('files', file))
  let response = await fetch(files ? '/api/tracks' : '/api/demo', {
    method: 'POST',
    body: files ? body : undefined,
    signal,
  })
  while (true) {
    const job: Job = await (await checked(response)).json()
    signal.throwIfAborted()
    if (job.status === 'failed') throw new ImportError(job.message, job.files)
    if (job.status === 'cancelled') return null
    if (job.result) return { ...job.result, id: job.id }
    report(job)
    await new Promise((resolve) => setTimeout(resolve, 450))
    response = await fetch('/api/jobs/' + job.id, { signal })
  }
}
