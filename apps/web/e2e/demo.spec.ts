import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('generated pair to seekable smart WAV', async ({ page }, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  const audio = page.locator('audio')
  const play = page.getByRole('button', { name: 'Play demo' })
  await expect(play).toBeEnabled({ timeout: 90000 })
  await expect(page.getByText('Beat matched', { exact: true })).toBeVisible()
  await expect(audio).toHaveCount(1)
  await expect(audio).toHaveJSProperty('readyState', 4)
  await expect(page.locator('.waves canvas').first()).toBeAttached()
  await page.screenshot({ path: testInfo.outputPath('studio.png'), fullPage: true })
  await play.click()
  await expect
    .poll(() => audio.evaluate((e: HTMLAudioElement) => e.currentTime))
    .toBeGreaterThan(0.1)
  await page.getByRole('button', { name: 'Original cut' }).click()
  await expect(audio).toHaveAttribute('src', /original$/)
  await expect(audio).toHaveJSProperty('paused', false)
  await page.getByRole('button', { name: 'Smart mix' }).click()
  await expect(audio).toHaveAttribute('src', /smart$/)
  await expect(audio).toHaveJSProperty('paused', false)
  await page.getByRole('button', { name: 'Pause' }).click()
  const seek = page.getByRole('slider', { name: 'Seek' })
  await seek.focus()
  await seek.press('End')
  await expect
    .poll(() => audio.evaluate((e: HTMLAudioElement) => e.currentTime))
    .toBeGreaterThan(18)
  await page.getByRole('button', { name: 'Restart preview' }).click()
  await expect.poll(() => audio.evaluate((e: HTMLAudioElement) => e.currentTime)).toBeLessThan(2)
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'WAV' }).click()
  const wav = await readFile(await (await download).path())
  expect(wav.subarray(0, 4).toString()).toBe('RIFF')
  expect(wav.length).toBeGreaterThan(3000000)
  await page.reload()
  await expect(play).toBeEnabled()
  await expect(audio).toHaveJSProperty('paused', true)
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.screenshot({ path: testInfo.outputPath('phone.png'), fullPage: true })
  expect(errors).toEqual([])
})

test('cancel an import, retry, play and remove the local pair', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Import tracks' })).toBeEnabled({ timeout: 90000 })
  const { result } = await (await page.request.post('/api/demo')).json()
  const files = await Promise.all(
    ['original', 'smart'].map(async (key) => ({
      name: 'Replay-' + key + '.wav',
      mimeType: 'audio/wav',
      buffer: await (await page.request.get(result[key].url)).body(),
    })),
  )
  const picker = page.locator('input[type=file]')
  const jobResponse = page.waitForResponse('**/api/tracks')
  await picker.setInputFiles(files)
  const { id } = await (await jobResponse).json()
  await page.getByRole('button', { name: 'Cancel job' }).click()
  await expect(page.getByRole('button', { name: 'Play demo' })).toBeEnabled({ timeout: 45000 })
  await expect(page.getByText(/Job cancelled/)).toBeVisible()
  expect((await (await page.request.get('/api/jobs/' + id)).json()).status).toBe('cancelled')
  await picker.setInputFiles(files)
  await expect(page.getByRole('heading', { name: 'Local pair' })).toBeVisible({ timeout: 45000 })
  await expect(page.getByRole('heading', { name: 'Replay-original' })).toBeVisible()
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  const audio = page.locator('audio')
  await expect(audio).toHaveJSProperty('paused', false)
  const url = await audio.getAttribute('src')
  await page.getByRole('button', { name: 'Local sessions' }).click()
  await expect(audio).toHaveJSProperty('paused', true)
  const dialog = page.getByRole('dialog')
  const current = dialog.getByRole('listitem').filter({ hasText: 'Current' })
  await current.getByRole('button', { name: 'Delete' }).click()
  await expect(current.getByText('Confirm delete')).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('sessions.png') })
  await current.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(current).toHaveCount(0)
  await expect(audio).not.toHaveAttribute('src')
  expect((await page.request.get(url!)).status()).toBe(404)
  const cancelled = dialog.getByRole('listitem').filter({ hasText: 'cancelled' }).first()
  await cancelled.getByRole('button', { name: 'Delete' }).click()
  await cancelled.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(dialog.getByText('Confirm delete')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Load demo' }).click()
  await expect(page.getByRole('button', { name: 'Play demo' })).toBeEnabled()
})

test('both file errors are visible and the previous pair survives', async ({ page }, testInfo) => {
  await page.goto('/')
  const play = page.getByRole('button', { name: 'Play demo' })
  await expect(play).toBeEnabled({ timeout: 90000 })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.locator('input[type=file]').setInputFiles(
    ['broken-' + 'a'.repeat(80) + '.wav', 'wrong.flac'].map((name) => ({
      name,
      mimeType: 'audio/wav',
      buffer: Buffer.from('bad file'),
    })),
  )
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('broken-')
  await expect(alert).toContainText('wrong.flac')
  await expect(alert.getByText(/Cannot decode/)).toHaveCount(2)
  await expect(play).toBeEnabled()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.screenshot({ path: testInfo.outputPath('errors.png'), fullPage: true })
  await page.getByRole('button', { name: 'Local sessions' }).click()
  const failed = page.getByRole('listitem').filter({ hasText: 'failed' }).first()
  await failed.getByRole('button', { name: 'Delete' }).click()
  await failed.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(page.getByText('Confirm delete')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(alert).toHaveCount(0)
  await page.locator('input[type=file]').setInputFiles([
    { name: 'empty.wav', mimeType: 'audio/wav', buffer: Buffer.alloc(0) },
    { name: 'other.wav', mimeType: 'audio/wav', buffer: Buffer.from('unprocessed') },
  ])
  await expect(alert).toContainText('empty.wav')
  await expect(alert).toContainText('Empty file')
  await expect(alert).not.toContainText('other.wav')
  await alert.getByRole('button', { name: 'Dismiss' }).click()
  await expect(alert).toHaveCount(0)
})
