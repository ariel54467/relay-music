import { expect, test } from 'vitest'
import { clock, relative, cueQuery, defaultSettings, presetName, presets } from './audio'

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
