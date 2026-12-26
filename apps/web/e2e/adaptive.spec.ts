import { expect, test, type Page } from '@playwright/test'

test('Auto DJ shows the early exit and can return to a full-length pair', async ({ page }) => {
  await page.goto('/')
  const edit = page.getByRole('button', { name: 'Edit cues' })
  const dialog = page.getByRole('dialog')
  await expect(edit).toBeEnabled({ timeout: 90000 })
  await edit.click()
  await dialog.getByRole('button', { name: 'Auto DJ', exact: true }).click()
  await expect(dialog.getByText(/can skip the last/)).toBeVisible()
  await dialog.getByRole('button', { name: 'Render preview' }).click()
  await expect(page.getByRole('heading', { name: 'Auto DJ' })).toBeVisible({ timeout: 60000 })
  await expect(page.locator('.reason')).toContainText('Music skipped')
  await expect(page.locator('.reason')).toContainText('ML helped rank the exits')
  await edit.click()
  const alternatives = dialog.getByRole('combobox', { name: 'Alternative transition' })
  const labels = await alternatives.locator('option').allTextContents()
  const exits = labels.map((text) => text.match(/Exit at ([\d.]+) s/)?.[1]).filter(Boolean)
  expect(new Set(exits).size).toBeGreaterThan(1)
  await dialog.getByRole('button', { name: 'Balanced' }).click()
  await dialog.getByRole('button', { name: 'Render preview' }).click()
  await expect(page.locator('.reason')).not.toContainText('Music skipped', { timeout: 30000 })
})

async function openAdaptive(page: Page) {
  await page.goto('/')
  const adaptive = page.getByRole('button', { name: 'Try adaptive' })
  await expect(adaptive).toBeEnabled({ timeout: 90000 })
  await adaptive.click()
  await expect(page.getByRole('button', { name: 'Try legacy 4-bar' })).toBeEnabled({
    timeout: 60000,
  })
}

test('compare engines, inspect the actual scores and audition an alternative', async ({
  page,
}, info) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await openAdaptive(page)
  const wav = page.getByRole('link', { name: 'WAV' })
  const original = await wav.getAttribute('href')
  await expect(page.locator('audio')).toHaveJSProperty('paused', false)
  await page.screenshot({ path: info.outputPath('adaptive.png'), fullPage: true })
  await page.getByRole('button', { name: 'Try legacy 4-bar' }).click()
  const restore = page.getByRole('button', { name: 'Restore adaptive' })
  await expect(restore).toBeEnabled({ timeout: 45000 })
  await expect(wav).not.toHaveAttribute('href', original!)
  await restore.click()
  await expect(wav).toHaveAttribute('href', original!, { timeout: 45000 })
  const edit = page.getByRole('button', { name: 'Edit cues' })
  const dialog = page.getByRole('dialog')
  const render = dialog.getByRole('button', { name: 'Render preview' })
  await edit.click()
  await dialog.getByText(/Heuristic score/).click()
  await expect(dialog.getByText('vocal', { exact: true }).locator('..')).toContainText('Unknown')
  await expect(dialog.locator('table tbody td')).toHaveCount(6)
  await dialog.getByText(/Rendered audio checks/).click()
  await expect(dialog.getByText('peak', { exact: true })).toBeVisible()
  await page.screenshot({ path: info.outputPath('evidence.png') })
  await page.setViewportSize({ width: 360, height: 760 })
  await expect.poll(() => dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  const choice = dialog.getByRole('combobox', { name: 'Alternative transition' })
  const [id] = await choice.selectOption({ index: 1 })
  await expect(dialog.getByText(/Candidate score breakdown/)).toBeVisible()
  await page.screenshot({ path: info.outputPath('alternative-phone.png') })
  const request = page.waitForRequest((req) => req.url().includes('candidate='))
  await render.click()
  expect(new URL((await request).url()).searchParams.get('candidate')).toBe(id)
  await expect(edit).toBeEnabled({ timeout: 60000 })
  await expect(wav).not.toHaveAttribute('href', original!)
  await edit.click()
  await expect(choice).toHaveValue(id)
  await dialog.getByRole('combobox', { name: 'Duration' }).selectOption('2')
  await dialog.getByRole('combobox', { name: 'Technique' }).selectOption('beat')
  await expect(choice).toHaveCount(0)
  await render.click()
  await expect(page.locator('.engine-switch')).toContainText('2 bars', { timeout: 60000 })
  await expect(page.locator('.reason')).toContainText('Beat-matched crossfade')
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
  await edit.click()
  await dialog.getByRole('combobox', { name: 'Technique' }).selectOption('cut')
  await expect(dialog.getByRole('combobox', { name: 'Duration' })).toHaveCount(0)
  await render.click()
  await expect(page.locator('.reason')).toContainText('Clean cut', { timeout: 45000 })
  await expect(page.locator('.stats')).toContainText('0.00 s')
  expect(errors).toEqual([])
})

test('blind playback hides plans and records only an explicit skip in the test library', async ({
  page,
}, info) => {
  await openAdaptive(page)
  await page.getByRole('button', { name: 'Blind A/B' }).click()
  const dialog = page.getByRole('dialog')
  await expect(page.locator('audio')).toHaveJSProperty('paused', true)
  const playA = dialog.getByRole('button', { name: 'Play A' })
  const playB = dialog.getByRole('button', { name: 'Play B' })
  await expect(playA).toBeVisible()
  await expect(dialog).not.toContainText(/BPM|Afterglow|Nightfall|adaptive|bass|\d+\.\d+/i)
  await expect(dialog.getByRole('button', { name: 'A is better' })).toBeDisabled()
  await page.screenshot({ path: info.outputPath('blind.png') })
  const a = page.waitForResponse('**/api/v1/listen/*/a')
  await playA.click()
  expect((await a).ok()).toBe(true)
  const b = page.waitForResponse('**/api/v1/listen/*/b')
  await playB.click()
  expect((await b).ok()).toBe(true)
  await expect(playA).toHaveAttribute('aria-pressed', 'false')
  await expect(dialog.getByRole('button', { name: 'Stop B' })).toBeVisible()
  await dialog.getByLabel('Rate my personal taste').check()
  const rating = page.waitForResponse('**/api/v1/feedback')
  await dialog.getByRole('button', { name: 'Skip' }).click()
  const saved = await rating
  expect(saved.status()).toBe(204)
  expect(saved.request().postDataJSON()).toMatchObject({
    objective: 'personal',
    choice: 'skip',
    listener: expect.stringMatching(/^[a-f\d-]{36}$/),
  })
  await expect(dialog.getByRole('status')).toContainText('Response saved locally')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Local sessions' }).click()
  await dialog.getByRole('button', { name: 'Remove all ratings' }).click()
  await dialog.getByRole('button', { name: 'Confirm removal' }).click()
  await expect(dialog.getByText('Local ratings deleted.')).toBeVisible()
  expect(await page.evaluate(() => localStorage.getItem('relay.listener'))).toBeNull()
})

test('adaptive playlist edits preserve occurrence order and reset to the playlist preset', async ({
  page,
}) => {
  await page.goto('/')
  const open = page.getByRole('button', { name: 'Five-track demo' })
  await expect(open).toBeEnabled({ timeout: 90000 })
  await open.click()
  const dialog = page.getByRole('dialog')
  await dialog.getByText('Playlist blend · Balanced').click()
  await dialog.getByRole('button', { name: 'Adaptive' }).click()
  await dialog.getByRole('button', { name: 'Score order' }).click()
  await expect(dialog.locator('.edge-score')).toHaveCount(4, { timeout: 90000 })
  await dialog.getByRole('button', { name: 'Preview tracks 1 and 2' }).click()
  const adaptive = page.getByRole('button', { name: 'Try legacy 4-bar' })
  await expect(adaptive).toBeEnabled({ timeout: 60000 })
  const names = page.locator('.transition-description b')
  const order = await names.allTextContents()
  const wav = page.getByRole('link', { name: 'WAV' })
  const url = await wav.getAttribute('href')
  await adaptive.click()
  await expect(page.getByRole('button', { name: 'Restore adaptive' })).toBeEnabled({
    timeout: 60000,
  })
  expect(await names.allTextContents()).toEqual(order)
  await page.getByRole('button', { name: 'Edit cues' }).click()
  await dialog.getByRole('button', { name: 'Reset cues' }).click()
  await expect(dialog.getByRole('button', { name: 'Adaptive' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await dialog.getByRole('button', { name: 'Render preview' }).click()
  await expect(wav).toHaveAttribute('href', url!, { timeout: 60000 })
  expect(await names.allTextContents()).toEqual(order)
})

test('render a five-track adaptive mix, seek, download and invalidate links after an edit', async ({
  page,
}, info) => {
  test.setTimeout(240000)
  await page.goto('/')
  const open = page.getByRole('button', { name: 'Five-track demo' })
  await expect(open).toBeEnabled({ timeout: 90000 })
  await open.click()
  const dialog = page.getByRole('dialog')
  await dialog.getByText('Playlist blend · Balanced').click()
  await dialog.getByRole('button', { name: 'Adaptive' }).click()
  await dialog.getByRole('combobox', { name: 'Technique' }).selectOption('dj')
  await dialog.getByRole('checkbox', { name: 'Preserve order' }).uncheck()
  await dialog.getByRole('button', { name: 'Optimize order' }).click()
  await expect(dialog.locator('.edge-score')).toHaveCount(4, { timeout: 90000 })
  await dialog.getByRole('button', { name: 'Preview tracks 1 and 2' }).click()
  const render = page.getByRole('button', { name: 'Render full mix' })
  await expect(render).toBeEnabled({ timeout: 60000 })
  await render.click()
  const audio = dialog.locator('audio')
  await expect(audio).toBeVisible({ timeout: 100000 })
  const sheet = await page.request.get(
    (await dialog.getByRole('link', { name: 'JSON cue sheet' }).getAttribute('href'))!,
  )
  const cues = await sheet.json()
  expect(cues.sources).toHaveLength(5)
  expect(cues.transitions).toHaveLength(4)
  for (const edge of cues.transitions) {
    expect(edge.technique).toBe('dj')
    expect(edge.bass_handoff_frame).toBeGreaterThan(edge.start_frame)
    expect(edge.bass_handoff_frame).toBeLessThan(edge.end_frame)
  }
  expect(cues.sources[4].end_frame).toBe(cues.frames)
  const wav = dialog.getByRole('link', { name: 'Full mix WAV' })
  const chunk = await page.request.get((await wav.getAttribute('href'))!, {
    headers: { Range: 'bytes=0-43' },
  })
  expect(chunk.status()).toBe(206)
  expect((await chunk.body()).readUInt32LE(40)).toBe(cues.frames * 4)
  await audio.evaluate(async (el: HTMLAudioElement) => {
    el.currentTime = 100
    await el.play()
  })
  await expect
    .poll(() => audio.evaluate((el: HTMLAudioElement) => el.currentTime))
    .toBeGreaterThan(100)
  await expect(page.locator('audio').first()).toHaveJSProperty('paused', true)
  await page.screenshot({ path: info.outputPath('full-mix.png') })
  const download = page.waitForEvent('download')
  await wav.click()
  expect((await download).suggestedFilename()).toBe('Relay-mix.wav')
  await page.getByRole('button', { name: 'Close full mix' }).click()
  await expect(page.getByRole('button', { name: 'Open full mix' })).toBeVisible()
  await page.getByRole('button', { name: 'Edit cues' }).click()
  await dialog.getByRole('combobox', { name: 'Technique' }).selectOption('cut')
  await dialog.getByRole('button', { name: 'Render preview' }).click()
  await expect(render).toBeEnabled({ timeout: 45000 })
  await expect(page.getByRole('button', { name: 'Open full mix' })).toHaveCount(0)
})
