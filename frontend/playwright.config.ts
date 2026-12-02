import { defineConfig } from '@playwright/test'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

const localPython = resolve('../.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = process.env.TAMIL_DUB_PYTHON ?? (existsSync(localPython) ? localPython : 'python')
const browser = process.env.TAMIL_DUB_BROWSER

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5191',
    browserName: 'chromium',
    channel: browser || undefined,
    trace: 'retain-on-failure',
  },
  webServer: [
    { command: `"${python}" -m tests.browser_server`, cwd: '../backend', url: 'http://127.0.0.1:8091/api/v1/health', timeout: 120_000 },
    { command: 'node node_modules/vite/bin/vite.js --host localhost --port 5191', url: 'http://localhost:5191',
      env: { TAMIL_DUB_API_TARGET: 'http://127.0.0.1:8091' }, timeout: 120_000 },
  ],
})
