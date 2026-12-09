import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const python = process.env.BOOKENGINE_E2E_PYTHON
if (!python || !process.env.BOOKENGINE_E2E_DATABASE) {
  throw new Error('Run npm run test:e2e to provision the PostgreSQL fixtures.')
}

const backend = fileURLToPath(new URL('../backend/', import.meta.url))
const quote = (value: string) => "'" + value.replaceAll("'", "'\\''") + "'"
const origin = 'http://127.0.0.1:4189'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  retries: 0,
  timeout: 45_000,
  use: {
    baseURL: origin,
    browserName: 'chromium',
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: quote(python) + ' manage.py runserver 127.0.0.1:8019 --noreload',
      url: 'http://127.0.0.1:8019/api/v1/health/',
      cwd: backend,
      reuseExistingServer: false,
    },
    {
      command: 'npm run build -- --outDir .e2e-dist && npm run preview -- --port 4189 --outDir .e2e-dist',
      url: origin,
      reuseExistingServer: false,
      timeout: 90_000,
    },
  ],
})
