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
export type Job = { id: string; status: string; message: string; result?: Pair; detail?: string }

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
  report: (text: string) => void,
) {
  const body = new FormData()
  files?.forEach((file) => body.append('files', file))
  let response = await fetch(files ? '/api/tracks' : '/api/demo', {
    method: 'POST',
    body: files ? body : undefined,
    signal,
  })
  while (true) {
    const job: Job = await response.json()
    if (!response.ok) throw new Error(job.detail || 'Cannot reach the audio engine.')
    if (job.status === 'failed') throw new Error(job.message)
    if (job.result) return job.result
    report(job.message)
    await new Promise((resolve) => setTimeout(resolve, 450))
    response = await fetch('/api/jobs/' + job.id, { signal })
  }
}
