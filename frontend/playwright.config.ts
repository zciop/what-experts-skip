import { defineConfig, devices } from '@playwright/test'

const port = 8123
const server = `uv run --locked uvicorn app.main:app --port ${port}`

/** Runs the finished build with a new, empty database. No key, so all answers are MOCK. */
export default defineConfig({
  testDir: 'e2e',
  globalSetup: './e2e/setup.ts',
  outputDir: '../data/e2e/results',
  forbidOnly: true,
  use: { baseURL: `http://127.0.0.1:${port}`, channel: 'chrome', trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1280, height: 800 } } },
    { name: 'phone', use: { ...devices['Pixel 7'], channel: 'chrome' } },
  ],
  webServer: {
    command: server,
    cwd: '../backend',
    url: `http://127.0.0.1:${port}/api/status`,
    env: { NEBIUS_API_KEY: '', DATABASE_PATH: 'data/e2e/app.sqlite3' },
  },
})
