import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'
export default defineConfig({
  testDir: './e2e',
  timeout: 120000,
  webServer: {
    command:
      'uv run --locked uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 18000',
    cwd: '../..',
    url: 'http://127.0.0.1:18000/api/health',
    reuseExistingServer: false,
    // Let a verification run use an isolated library without touching prior test sessions.
    env: {
      RELAY_DATA:
        process.env.RELAY_TEST_DATA || resolve(import.meta.dirname, '../../.relay/test-audio'),
      RELAY_PORT: '18000',
    },
    timeout: 90000,
  },
  expect: { timeout: 8000 },
  use: {
    baseURL: 'http://127.0.0.1:18000',
    channel: 'msedge',
    viewport: { width: 1440, height: 900 },
  },
})
