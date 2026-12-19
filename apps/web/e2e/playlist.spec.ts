import { expect, test } from '@playwright/test'

test('five-track demo, lock first, move and preview a different transition', async ({
  page,
}, testInfo) => {
  await page.goto('/')
  const demo = page.getByRole('button', { name: 'Five-track demo' })
  await expect(demo).toBeEnabled({ timeout: 90000 })
  await demo.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('listitem')).toHaveCount(5)
  await dialog.getByLabel('Preserve order').uncheck()
  await dialog.getByLabel('Lock first').check()
  await expect(dialog.getByRole('button', { name: 'Move track 2 up' })).toBeDisabled()
  await dialog.getByRole('button', { name: 'Move track 2 down' }).click()
  await expect(dialog.getByRole('listitem').nth(1)).toContainText('Low Tide')
  await page.screenshot({ path: testInfo.outputPath('playlist.png') })
  await dialog.getByRole('button', { name: 'Preview tracks 1 and 2' }).click()
  await expect(page.getByRole('heading', { name: 'Low Tide' })).toBeVisible({ timeout: 45000 })
  await page.getByRole('button', { name: /Playlist order/ }).click()
  await expect(dialog.getByLabel('Lock first')).toBeChecked()
  await expect(dialog.getByRole('listitem').first()).toContainText('Afterglow')
})

test('score, optimize, undo and preview a locked plan', async ({ page }, testInfo) => {
  await page.goto('/')
  const open = page.getByRole('button', { name: 'Five-track demo' })
  await expect(open).toBeEnabled({ timeout: 90000 })
  await open.click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Score order' }).click()
  await expect(dialog.getByText(/99.9 \/ 400/)).toBeVisible({ timeout: 90000 })
  await expect(dialog.locator('.edge-score')).toHaveCount(4)
  await dialog.getByLabel('Preserve order').uncheck()
  await dialog.getByRole('button', { name: 'Optimize order' }).click()
  await expect(dialog.getByText(/99.9 → 218.2/)).toBeVisible()
  await expect(dialog.getByRole('listitem').first()).toContainText('Overpass')
  await page.screenshot({ path: testInfo.outputPath('optimized.png') })
  await dialog.getByRole('button', { name: 'Undo order' }).click()
  await dialog.getByLabel('Lock first').check()
  await dialog.getByRole('button', { name: 'Optimize order' }).click()
  await expect(dialog.getByText(/99.9 → 197.0/)).toBeVisible()
  await expect(dialog.getByRole('listitem').first()).toContainText('Afterglow')
  await expect(dialog.getByRole('listitem').nth(1)).toContainText('Nightfall')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => dialog.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('optimized-phone.png') })
  const response = page.waitForResponse('**/api/v1/render/*/2')
  await dialog.getByRole('button', { name: 'Preview tracks 3 and 4' }).click()
  expect((await response).ok()).toBe(true)
  await expect(page.locator('.pair')).toContainText('Streetlights', { timeout: 45000 })
  await expect(page.locator('.pair')).toContainText('Overpass')
  const nav = page.getByRole('navigation', { name: 'Transitions' })
  const order = await nav.getByRole('button').allTextContents()
  await page.getByRole('button', { name: 'Fixed fade' }).click()
  await expect(page.locator('audio')).toHaveAttribute('src', /fixed$/)
  expect(await nav.getByRole('button').allTextContents()).toEqual(order)
  await nav.getByRole('button').first().click()
  await expect(page.locator('.pair')).toContainText('Afterglow', { timeout: 45000 })
  await expect(page.getByRole('button', { name: 'Fixed fade' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expect(page.locator('audio')).toHaveAttribute('src', /fixed$/)
  await page.getByRole('button', { name: /Playlist order/ }).click()
  await expect(dialog.getByLabel('Lock first')).toBeChecked()
  await dialog.getByRole('button', { name: 'Move track 2 down' }).click()
  await expect(dialog.locator('.edge-score')).toHaveCount(0)
})

test('keyboard transitions, a shared transport and a narrow playlist', async ({
  page,
}, testInfo) => {
  await page.goto('/')
  const demo = page.getByRole('button', { name: 'Five-track demo' })
  await expect(demo).toBeEnabled({ timeout: 90000 })
  await page.getByRole('button', { name: 'Play demo' }).click()
  await demo.click()
  const dialog = page.getByRole('dialog')
  const audio = page.locator('audio')
  await expect(audio).toHaveJSProperty('paused', false)
  await dialog.getByRole('button', { name: 'Pause preview' }).click()
  const seek = dialog.getByRole('slider', { name: 'Seek current preview' })
  await seek.focus()
  await seek.press('Home')
  await seek.press('ArrowRight')
  await expect
    .poll(() => audio.evaluate((el: HTMLAudioElement) => el.currentTime))
    .toBeCloseTo(0.01)
  await dialog.getByLabel('Preserve order').uncheck()
  const first = dialog.getByRole('button', { name: 'Preview tracks 1 and 2' })
  const second = dialog.getByRole('button', { name: 'Preview tracks 2 and 3' })
  await first.focus()
  await page.keyboard.press('ArrowDown')
  await expect(second).toBeFocused()
  await page.keyboard.press('Alt+ArrowUp')
  await expect(first).toBeFocused()
  await expect(dialog.getByRole('listitem').first()).toContainText('Overpass')
  await page.keyboard.press('Enter')
  const list = page.getByRole('navigation', { name: 'Transitions' })
  await expect(list.getByRole('button')).toHaveCount(4, { timeout: 45000 })
  await expect(list.locator('[aria-current]')).toContainText('Overpass → Afterglow')
  await list.locator('[aria-current]').focus()
  await page.keyboard.press('End')
  await expect(list.getByRole('button').last()).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(list.locator('[aria-current]')).toContainText('Streetlights → Nightfall', {
    timeout: 45000,
  })
  await expect(page.locator('.pair')).toContainText('Streetlights')
  await page.screenshot({ path: testInfo.outputPath('queue.png'), fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('button', { name: /Playlist order/ }).click()
  await expect(dialog.locator('[aria-current]')).toBeFocused()
  await expect(dialog.getByRole('slider', { name: 'Seek current preview' })).toBeInViewport()
  await dialog.getByRole('button', { name: 'Play preview' }).click()
  await expect(audio).toHaveJSProperty('paused', false)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(audio).toHaveCount(1)
  await expect(audio).toHaveJSProperty('paused', false)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  await expect(list.locator('[aria-current]')).toBeInViewport({ ratio: 0.95 })
  // Full-page capture resets the horizontal scroll offset in Edge.
  await page.screenshot({ path: testInfo.outputPath('queue-phone.png') })
})

test('long manifest reports a failed source on every occurrence and allows retry', async ({
  page,
}, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Import tracks' })).toBeEnabled({ timeout: 90000 })
  await page.setViewportSize({ width: 360, height: 740 })
  await page.locator('input[type=file]').setInputFiles([
    {
      name: 'all.m3u',
      mimeType: 'text/plain',
      buffer: Buffer.from(Array(200).fill('bad.wav').join('\n')),
    },
    { name: 'bad.wav', mimeType: 'audio/wav', buffer: Buffer.from('invalid') },
  ])
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('listitem')).toHaveCount(200)
  await dialog.getByRole('button', { name: 'Score order' }).click()
  await expect(dialog.locator('.issue')).toHaveCount(200)
  await expect(dialog.getByRole('alert')).toContainText('Cannot decode')
  const first = dialog.getByRole('button', { name: 'Preview tracks 1 and 2', exact: true })
  await first.focus()
  await page.keyboard.press('End')
  await expect(dialog.getByRole('button', { name: 'Preview tracks 199 and 200' })).toBeFocused()
  await page.screenshot({ path: testInfo.outputPath('long.png') })
  await expect(dialog.getByRole('button', { name: 'Play preview' })).toBeInViewport()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Retry playlist' }).click()
  await expect(dialog.getByRole('listitem')).toHaveCount(200)
  await expect.poll(() => dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
})

test('M3U resolution preserves repeated local files', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Import tracks' })).toBeEnabled({ timeout: 90000 })
  const { result } = await (await page.request.post('/api/demo')).json()
  const wav = await (await page.request.get(result.smart.url)).body()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.locator('input[type=file]').setInputFiles([
    {
      name: 'order.m3u8',
      mimeType: 'text/plain',
      buffer: Buffer.from('#EXTM3U\na.wav\nmissing.wav\na.wav\nhttps://example.org/a.wav'),
    },
    { name: 'a.wav', mimeType: 'audio/wav', buffer: wav },
    { name: 'extra.wav', mimeType: 'audio/wav', buffer: wav },
  ])
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText(/2 unresolved/)).toBeVisible()
  const preview = dialog.getByRole('button', { name: 'Preview tracks 2 and 3' })
  await expect(preview).toBeDisabled()
  await dialog.getByLabel('Match track 2').selectOption('1')
  await dialog.getByRole('button', { name: 'Skip' }).last().click()
  await expect(dialog.getByRole('listitem')).toHaveCount(3)
  await expect.poll(() => dialog.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true)
  const pending = page.waitForResponse('**/api/tracks')
  await preview.click()
  const { id } = await (await pending).json()
  await expect(page.getByRole('heading', { name: 'Local playlist' })).toBeVisible({
    timeout: 45000,
  })
  await expect(page.locator('.pair')).toContainText('extra')
  await expect(page.locator('.track h3').last()).toHaveText('a')
  await page.getByRole('button', { name: /Playlist order/ }).click()
  await expect(dialog.getByRole('listitem')).toHaveCount(3)
  const pendingAnalysis = page.waitForResponse('**/api/v1/analysis')
  await dialog.getByRole('button', { name: 'Score order' }).click()
  const analysis = await (await pendingAnalysis).json()
  expect(analysis.files).toHaveLength(2)
  await expect(dialog.locator('.edge-score')).toHaveCount(2, { timeout: 45000 })
  const planned = page.waitForResponse('**/api/v1/render/*/0')
  await dialog.getByRole('button', { name: 'Preview tracks 1 and 2' }).click()
  const render = await (await planned).json()
  await expect(page.locator('.track h3').last()).toHaveText('extra', { timeout: 45000 })
  const list = page.getByRole('navigation', { name: 'Transitions' })
  await expect(list.getByRole('button')).toHaveCount(2)
  await expect(list.locator('[aria-current]')).toContainText('a.wav → extra.wav')
  for (const key of [id, render.id, analysis.id])
    expect((await page.request.delete('/api/sessions/' + key)).status()).toBe(204)
})
