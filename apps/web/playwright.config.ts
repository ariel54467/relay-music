import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './e2e',
  timeout: 120000,
  webServer: {
    command: 'uv run --locked uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000',
    cwd: '../..',
    url: 'http://127.0.0.1:8000/api/health',
    reuseExistingServer: true,
    timeout: 90000,
  },
  expect: { timeout: 8000 },
  use: {
    baseURL: 'http://127.0.0.1:8000',
    channel: 'msedge',
    viewport: { width: 1440, height: 900 },
  },
})
