import { requestJob, upload, type Job, type Pair } from './audio'

export type Source = { name: string; file?: File; demo?: number; bpm?: number }
type Analysis = { id: string; sources: number[] }
type Plan = {
  id: string
  order: number[]
  edges: Pair['plan'][]
  baseline: number
  total: number
  method: 'preserved' | 'exact' | 'heuristic'
  adjusted: number
}
export type Entry = {
  id: number
  name: string
  source: number | null
  issue?: 'missing' | 'ambiguous' | 'remote'
  matches: number[]
}
export type Playlist = {
  sources: Source[]
  entries: Entry[]
  preserve: boolean
  lockFirst: boolean
  analysis?: Analysis
  plan?: Plan
  before?: Entry[]
}
export type Selection = { list: Playlist; index: number }
export const manifest = (f: File) => /\.m3u8?$/i.test(f.name)

function normalize(name: string) {
  return name.normalize('NFC').toLowerCase()
}

export function playlist(sources: Source[]): Playlist {
  if (sources.length < 2 || sources.length > 200) throw new Error('Choose two to 200 tracks.')
  return {
    sources,
    preserve: true,
    lockFirst: false,
    entries: sources.map(({ name }, id) => ({ id, name, source: id, matches: [id] })),
  }
}

export function localPlaylist(files: File[], text?: string): Playlist {
  const sources = files.map((file) => ({ file, name: file.name }))
  if (text === undefined) return playlist(sources)
  const lines = text
    .split(/\r\n?|\n/)
    .map((s) => s.trim())
    .filter((s) => s && !s.startsWith('#'))
  if (lines.length < 2 || lines.length > 200)
    throw new Error('A playlist needs two to 200 entries.')
  const entries: Entry[] = lines.map((line, id) => {
    if (/^(?:[a-z][a-z\d+.-]*:|[\\/]{2})/i.test(line) && !/^[a-z]:[\\/](?![\\/])/i.test(line))
      return { id, name: 'Non-local entry', source: null, issue: 'remote', matches: [] }
    const name = line.split(/[\\/]/).pop() || ''
    const matches = files.flatMap((file, i) =>
      normalize(file.name) === normalize(name) ? [i] : [],
    )
    if (matches.length === 1) return { id, name, source: matches[0], matches }
    return { id, name, source: null, issue: matches.length ? 'ambiguous' : 'missing', matches }
  })
  return { sources, entries, preserve: true, lockFirst: false }
}

export async function readSelection(selection: File[]) {
  const manifests = selection.filter(manifest)
  if (manifests.length > 1) throw new Error('Select one playlist together with its audio files.')
  const files = selection.filter((f) => !manifest(f))
  if (!files.length) throw new Error('Choose the playlist and its audio files together.')
  if (files.length > 200) throw new Error('Select at most 200 audio files.')
  if (!manifests.length) return localPlaylist(files)
  if (manifests[0].size > 1024 * 1024) throw new Error('Choose a playlist smaller than 1 MiB.')
  const data = await manifests[0].arrayBuffer()
  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(data)
  } catch {
    throw new Error('Save the playlist in UTF-8 and try again.')
  }
  return localPlaylist(files, text)
}

export function move(list: Playlist, from: number, to: number) {
  if (
    list.preserve ||
    Math.min(from, to) < (list.lockFirst ? 1 : 0) ||
    Math.max(from, to) >= list.entries.length ||
    from === to
  )
    return list
  const entries = [...list.entries]
  entries.splice(to, 0, entries.splice(from, 1)[0])
  return { ...list, entries, plan: undefined, before: undefined }
}

export async function planPlaylist(
  list: Playlist,
  signal: AbortSignal,
  report: (job: Job<unknown>) => void,
) {
  const used = [...new Set(list.entries.map((e) => e.source!))].sort((a, b) => a - b)
  const demo = list.sources[0].demo !== undefined
  let analysis = list.analysis
  if (!analysis || !used.every((i) => analysis!.sources.includes(i))) {
    const sources = demo ? list.sources.map((_, i) => i) : used
    const result = await requestJob<{ version: string }>(
      demo ? '/api/v1/analysis/demo' : '/api/v1/analysis',
      demo ? {} : { body: upload(sources.map((i) => list.sources[i].file!)) },
      signal,
      report,
    )
    if (!result) return null
    analysis = { id: result.id, sources }
  }
  const entries = list.entries.map((e) => ({
    id: e.id,
    source: analysis.sources.indexOf(e.source!),
  }))
  const plan = await requestJob<Plan>(
    '/api/v1/plans',
    {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        analysis_id: analysis.id,
        entries,
        preserve: list.preserve,
        lock_first: list.lockFirst,
      }),
    },
    signal,
    report,
  )
  if (!plan) return null
  const byId = new Map(list.entries.map((e) => [e.id, e]))
  return {
    ...list,
    before: list.entries,
    entries: plan.order.map((id) => byId.get(id)!),
    analysis,
    plan,
  }
}
