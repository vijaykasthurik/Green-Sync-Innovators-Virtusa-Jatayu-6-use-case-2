// One circular from upload to a rolled-back rule, in a browser. It has a bank of its own, because it
// changes the live rule. The AI answers are recorded ones: tests/fixtures/test_circular/README.md.
import { defineConfig } from '@playwright/test';
import { resolve } from 'node:path';
import base from '../playwright.config';

const repo = resolve(__dirname, '..', '..');
const py = process.env.PYTHON ?? resolve(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const data = resolve(repo, 'storage', 'e2e-lifecycle');
const port = Number(process.env.E2E_PORT ?? 8011);
const noKeys = Object.fromEntries([
  'TYPHOON_API_KEY_1', 'TYPHOON_API_KEY_2', 'TYPHOON_API_KEY_3', 'TYPHOON_API_KEY_4',
  'BEDROCK_API_KEY_1', 'BEDROCK_API_KEY_2', 'BEDROCK_API_KEY_3', 'BEDROCK_API_KEY_4', 'BEDROCK_API_KEY_5',
  'NVIDIA_API_KEY',
].map((k) => [k, '']));

export default defineConfig({
  ...base,
  testDir: '.',
  testMatch: /.*\.flow\.ts/,
  timeout: 240_000,
  use: { ...base.use, baseURL: `http://127.0.0.1:${port}`, contextOptions: { reducedMotion: 'reduce' }, actionTimeout: 15_000 },
  webServer: {
    command: `"${py}" e2e/lifecycle/setup.py "${data}" && "${py}" -m src.api.app`,
    cwd: repo,
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      ...noKeys, // empty on purpose: an answer that was not recorded fails, and nothing is sent out
      DATABASE_URL: `sqlite:///${resolve(data, 'pipeline.db')}`,
      LLM_CACHE: '1',
      API_DATA_DIR: resolve(data, 'api'),
      API_LLM_CACHE_DIR: resolve(data, 'ai'),
      API_INGESTION_DB: resolve(data, 'pipeline.db'),
      API_PORT: String(port),
      API_SECURE_COOKIES: 'false',
      API_SESSION_SECRET: 'e2e-session-secret',
      API_LOGIN_RATE_PER_MINUTE: '200',
      ROLLOUT_MIN_STAGE_SECONDS: '0', // the wait at each stage has its own tests
      PYTHONUTF8: '1',
    },
  },
});
