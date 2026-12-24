import { defineConfig, devices } from '@playwright/test';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const py =
  process.env.PYTHON ??
  resolve(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const data = resolve(repo, 'storage', 'e2e-api');
const port = Number(process.env.E2E_PORT ?? 8010);

export default defineConfig({
  testDir: resolve(repo, 'e2e'),
  testMatch: /.*\.spec\.ts/,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: resolve(repo, 'web', 'playwright-report') }]],
  outputDir: resolve(repo, 'web', 'test-results'),
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: process.env.E2E_VIDEO ? { mode: 'on', size: { width: 1440, height: 900 } } : 'off',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        launchOptions: {
          args: ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'],
        },
      },
    },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'], viewport: { width: 1440, height: 900 } },
    },
  ],
  webServer: {
    command: `"${py}" e2e/seed_api_data.py "${data}" && "${py}" -m src.api.app`,
    cwd: repo,
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      API_DATA_DIR: data,
      API_PORT: String(port),
      API_SECURE_COOKIES: 'false',
      API_SESSION_SECRET: 'e2e-session-secret',
      API_LOGIN_RATE_PER_MINUTE: '200',
      API_UPLOAD_RATE_PER_MINUTE: '200',
      API_LOG_JSON: 'true',
    },
  },
});
