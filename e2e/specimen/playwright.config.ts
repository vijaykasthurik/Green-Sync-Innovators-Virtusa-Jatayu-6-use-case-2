// The specimen policy and the specimen circular through the whole product, in a browser.
// The bank is made new for every run. The AI answers are recorded; E2E_AI=live asks the real service.
// The embedding service is a stand-in that counts words: see embedding_stand_in.py.
import { defineConfig } from '@playwright/test';
import { resolve } from 'node:path';
import lifecycle from '../lifecycle/playwright.config';

const repo = resolve(__dirname, '..', '..');
const py = process.env.PYTHON ?? resolve(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const data = process.env.E2E_SPECIMEN_DATA ?? resolve(repo, 'storage', 'e2e-specimen');
const port = Number(process.env.E2E_PORT ?? 8012);
const embed = port + 1000;
const { env } = lifecycle.webServer as { env: Record<string, string> };
const live = process.env.E2E_AI === 'live';

export default defineConfig({
  ...lifecycle,
  testDir: '.',
  timeout: live ? 900_000 : 400_000,
  use: { ...lifecycle.use, baseURL: `http://127.0.0.1:${port}` },
  webServer: [
    { command: `"${py}" e2e/specimen/embedding_stand_in.py ${embed}`, cwd: repo, url: `http://127.0.0.1:${embed}/api/tags`, reuseExistingServer: false },
    {
      command: `"${py}" e2e/lifecycle/setup.py "${data}" tests/fixtures/specimen_pair/ai_answers && "${py}" -m src.api.app`,
      cwd: repo,
      url: `http://127.0.0.1:${port}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        ...(live ? Object.fromEntries(Object.entries(env).filter(([k]) => !k.endsWith('_KEY') && !k.includes('_KEY_'))) : env),
        API_DATA_DIR: resolve(data, 'api'),
        API_LLM_CACHE_DIR: resolve(data, 'ai'),
        API_INGESTION_DB: resolve(data, 'pipeline.db'),
        API_PORT: String(port),
        OLLAMA_BASE_URL: `http://127.0.0.1:${embed}/v1`,
        API_EMBED_HEALTH_URL: `http://127.0.0.1:${embed}/api/tags`,
      },
    },
  ],
});
