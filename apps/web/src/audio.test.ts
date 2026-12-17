import { expect, test } from 'vitest'
import { clock, relative } from './audio'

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
