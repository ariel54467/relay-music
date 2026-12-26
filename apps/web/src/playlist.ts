import {
  blendRequest,
  defaultSettings,
  editRequest,
  presets,
  requestJob,
  sameSettings,
  upload,
  type Blend,
  type Job,
  type Pair,
  type Settings,
  type Track,
} from './audio'

export type Source = { name: string; file?: File; demo?: number; bpm?: number }
type Analysis = { id: string; sources: number[]; tracks: Track[] }
type Plan = {
  id: string
  order: number[]
  edges: Pair['plan'][]
  edits: Record<string, Settings>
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
  blend: Blend
  analysis?: Analysis
  plan?: Plan
  before?: Entry[]
}
export type Selection = { list: Playlist; index: number }
export type ExportedMix = {
  id: string
  planId: string
  wav: string
  cues: string
  frames: number
}

export function canExport(list: Playlist) {
  return (
    !!list.analysis &&
    !!list.plan?.edges.length &&
    list.plan.edges.every((edge) => edge.technique && edge.technique !== 'legacy')
  )
}

function adaptiveSettings<T extends Blend>(settings: T) {
  if (settings.adaptive) return settings
  return {
    ...settings,
    adaptive: true,
    technique: settings.fade ? ('native' as const) : ('auto' as const),
  }
}

export async function renderMix(
  list: Playlist,
  signal: AbortSignal,
  report: (job: Job<unknown>) => void,
  pairSettings?: Settings,
): Promise<ExportedMix | null> {
  if (!canExport(list)) {
    // Prepare a separate plan so exporting never changes the studio order or preview.
    const edits = Object.fromEntries(
      Object.entries(list.plan?.edits ?? {}).map(([id, settings]) => [
        id,
        editRequest(adaptiveSettings(settings)),
      ]),
    )
    if (pairSettings) edits[0] = editRequest(adaptiveSettings(pairSettings))
    const prepared = await requestPlan(
      { ...list, preserve: true, blend: adaptiveSettings(list.blend) },
      signal,
      report,
      edits,
    )
    if (!prepared) return null
    list = prepared
  }
  if (!list.plan || !list.analysis || !canExport(list))
    throw new Error('Could not prepare every transition for the full mix.')
  const { id: planId } = list.plan
  // Upload the analysis files once in their original order, even after reordering or repeats.
  const options =
    list.sources[0].demo !== undefined
      ? {}
      : {
          body: upload(list.analysis.sources.map((i) => list.sources[i].file!)),
        }
  const data = await requestJob<Omit<ExportedMix, 'planId' | 'id'>>(
    '/api/v1/export/' + planId,
    options,
    signal,
    report,
  )
  return data && { ...data, planId }
}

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
    blend: presets.Balanced,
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
  return { sources, entries, preserve: true, lockFirst: false, blend: presets.Balanced }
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

export function usedSources(list: Playlist) {
  if (list.sources[0].demo !== undefined) return list.sources.map((_, i) => i)
  return [...new Set(list.entries.flatMap((e) => (e.source === null ? [] : [e.source])))].sort(
    (a, b) => a - b,
  )
}

export function describeEdge(list: Playlist, index: number) {
  const names = list.entries
    .slice(index, index + 2)
    .map((entry) => list.sources[entry.source!]?.name ?? entry.name)
  return names.join(' → ')
}

export function focusTarget(key: string, index: number, count: number) {
  switch (key) {
    case 'ArrowDown':
    case 'ArrowRight':
      return Math.min(count - 1, index + 1)
    case 'ArrowUp':
    case 'ArrowLeft':
      return Math.max(0, index - 1)
    case 'Home':
      return 0
    case 'End':
      return count - 1
  }
}

type Edit = { index: number; settings: Settings }

export function planEdits(list: Playlist, edit?: Edit): Record<string, Settings> {
  if (!edit) return {}
  const edits = Object.fromEntries(
    Object.entries(list.plan?.edits ?? {}).map(([id, settings]) => [id, editRequest(settings)]),
  )
  const id = list.entries[edit.index].id
  const defaults = { ...defaultSettings, ...list.blend }
  if (sameSettings(defaults, edit.settings)) delete edits[id]
  else edits[id] = editRequest(edit.settings)
  return edits
}

export async function planPlaylist(
  list: Playlist,
  signal: AbortSignal,
  report: (job: Job<unknown>) => void,
  edit?: Edit,
) {
  return requestPlan(list, signal, report, planEdits(list, edit), !!edit || list.preserve)
}

async function requestPlan(
  list: Playlist,
  signal: AbortSignal,
  report: (job: Job<unknown>) => void,
  edits: Record<string, Settings>,
  preserve = list.preserve,
) {
  const used = usedSources(list)
  const demo = list.sources[0].demo !== undefined
  let analysis = list.analysis
  if (!analysis || !used.every((i) => analysis!.sources.includes(i))) {
    const sources = used
    const result = await requestJob<{ tracks: Track[] }>(
      demo ? '/api/v1/analysis/demo' : '/api/v1/analysis',
      demo ? {} : { body: upload(sources.map((i) => list.sources[i].file!)) },
      signal,
      report,
    )
    if (!result) return null
    analysis = { id: result.id, sources, tracks: result.tracks }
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
        preserve,
        lock_first: list.lockFirst,
        ...blendRequest(list.blend),
        edits,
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
