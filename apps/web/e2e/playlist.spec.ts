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
  expect((await page.request.delete('/api/sessions/' + id)).status()).toBe(204)
})
