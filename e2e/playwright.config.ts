import { defineConfig } from '@playwright/test'

const baseURL = process.env.BEHIND6_E2E_BASE_URL
if (!baseURL) {
  throw new Error('BEHIND6_E2E_BASE_URL is required. Run e2e/run.sh.')
}

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: process.env.BEHIND6_E2E_REPORT ?? 'playwright-report' }]],
  use: {
    baseURL,
    headless: true,
    viewport: { width: 1440, height: 960 },
    acceptDownloads: true,
    trace: 'off',
    screenshot: 'only-on-failure',
    launchOptions: {
      args: ['--autoplay-policy=no-user-gesture-required'],
    },
  },
})
