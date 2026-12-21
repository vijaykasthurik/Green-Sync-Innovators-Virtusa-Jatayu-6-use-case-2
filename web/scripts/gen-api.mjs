// Generates src/api/schema.d.ts from the FastAPI OpenAPI document (no hand-written duplicates).
import { execFileSync } from 'node:child_process';
import { existsSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, '..', '..');
const py = process.env.PYTHON ?? [resolve(repo, '.venv/Scripts/python.exe'), resolve(repo, '../ui-production/.venv/Scripts/python.exe'), resolve(repo, '.venv/bin/python')].find((p) => existsSync(p));
const json = execFileSync(py, ['-c', 'import json;from src.api.app import create_app;print(json.dumps(create_app().openapi()))'], { cwd: repo, env: { ...process.env, API_LOG_JSON: 'false' } });
const out = resolve(here, '..', 'openapi.json');
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, json);
execFileSync(process.execPath, [resolve(here, '..', 'node_modules/openapi-typescript/bin/cli.js'), out, '-o', resolve(here, '..', 'src/api/schema.d.ts')], { stdio: 'inherit' });
