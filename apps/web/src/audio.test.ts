import { expect, test, vi } from 'vitest'
import {
  clock,
  relative,
  cueQuery,
  defaultSettings,
  presetName,
  presets,
  withTechnique,
  sameSettings,
  getSessions,
} from './audio'

test('presets have distinct settings and report custom adjustments', () => {
  expect(cueQuery({ ...defaultSettings, ...presets.Balanced })).toBe('')
  expect(cueQuery({ ...defaultSettings, ...presets.Gentle })).toBe('?tolerance=0.01')
  expect(cueQuery({ ...defaultSettings, ...presets['Native fade'] })).toBe('?fade=3')
  for (const [name, value] of Object.entries(presets)) expect(presetName(value)).toBe(name)
  expect(presetName({ tolerance: 0.02, fade: null })).toBe('Custom')
  expect(presetName({ tolerance: 0.03, fade: 2 })).toBe('Custom')
})

test('transport time floors only complete seconds', () => {
  expect(clock(0)).toBe('0:00')
  expect(clock(119.99)).toBe('1:59')
  expect(clock(120.1)).toBe('2:00')
})

test('wave ruler is relative to the transition', () => {
  expect(relative(-6.24)).toBe('−6.2s')
  expect(relative(-0.001)).toBe('+0.0s')
  expect(relative(8)).toBe('+8.0s')
})

test('explicit zero cues and tempo limits survive a request', () => {
  expect(cueQuery(defaultSettings)).toBe('')
  expect(cueQuery({ tolerance: 0, end: 25.5, entry: 0, fade: null })).toBe(
    '?tolerance=0&end=25.5&entry=0',
  )
  expect(cueQuery({ ...defaultSettings, fade: 2.5 })).toBe('?fade=2.5')
})

test('adaptive settings carry a specific choice without changing legacy requests', () => {
  const edit = {
    ...defaultSettings,
    ...presets.Adaptive,
    entry: 0,
    candidate: 'bass-8 + A',
  }
  for (const bars of [2, 4, 8, 16] as const) {
    const params = new URLSearchParams(cueQuery({ ...edit, bars, technique: 'bass' }))
    expect(Object.fromEntries(params)).toEqual({
      adaptive: 'true',
      entry: '0',
      technique: 'bass',
      candidate: 'bass-8 + A',
      bars: String(bars),
    })
  }
  expect(cueQuery({ ...edit, ...presets.Balanced })).toBe('?entry=0')
  expect(sameSettings(edit, { ...edit, candidate: null })).toBe(false)
  expect(
    sameSettings(defaultSettings, {
      end: null,
      entry: null,
      tolerance: 0.03,
      fade: null,
    }),
  ).toBe(true)
})

test('switching techniques clears incompatible duration fields', () => {
  const beat = { ...presets.Adaptive, technique: 'beat', bars: 8 } as const
  const native = withTechnique(beat, 'native')
  expect(native).toMatchObject({ bars: null, fade: 3 })
  expect(withTechnique(native, 'cut')).toMatchObject({
    bars: null,
    fade: null,
  })
  expect(withTechnique(native, 'eq')).toMatchObject({ bars: null, fade: null })
  expect(withTechnique(beat, 'ambient')).toMatchObject({
    bars: null,
    fade: null,
  })
  expect(withTechnique(beat, 'bass')).toMatchObject({ bars: 8, fade: null })
})

test('non-JSON HTTP errors retain a useful status', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response('<html>Bad Gateway</html>', { status: 502 })),
  )
  try {
    await expect(getSessions()).rejects.toMatchObject({
      message: 'Request failed (HTTP 502). Try again or restart Relay.',
      files: [],
    })
  } finally {
    vi.unstubAllGlobals()
  }
})

test('structured server errors retain their detail and failing files', async () => {
  const files = [{ name: 'test.wav', status: 'failed', error: 'Cannot decode.' }]
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Import failed.', files }), {
        status: 413,
      }),
    ),
  )
  try {
    await expect(getSessions()).rejects.toMatchObject({
      message: 'Import failed.',
      files,
      results: files,
    })
  } finally {
    vi.unstubAllGlobals()
  }
})
