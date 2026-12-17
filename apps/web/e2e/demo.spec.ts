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

test('import two local WAV files through the studio', async ({ page }) => {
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
  await page.locator('input[type=file]').setInputFiles(files)
  await expect(page.getByRole('heading', { name: 'Local pair' })).toBeVisible({ timeout: 45000 })
  await expect(page.getByRole('heading', { name: 'Replay-original' })).toBeVisible()
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect(page.locator('audio')).toHaveJSProperty('paused', false)
})
