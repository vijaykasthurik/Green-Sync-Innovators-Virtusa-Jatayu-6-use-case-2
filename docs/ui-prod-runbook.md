# Circular Check web UI — runbook

The web UI sits on top of the existing backend, unchanged. `src/api` is a thin FastAPI adapter. It
runs `scripts.run_pipeline.run_end_to_end` in one worker process per check, tails the backend's own
C6 audit log, and serves plain-language read models and a live event stream (SSE) to the React
app in `web/`.

```
Browser ──HTTPS──▶ web (nginx: SPA + /api proxy)  or  api (serves web/dist itself)
                         │
                         ▼
                   api  (FastAPI: auth, uploads, read models, SSE)
                         │ storage/api/runs/<run_id>/job.json, events.jsonl
                         ▼
                   supervisor (in the api process, or the `worker` container)
                         │ one child process per check: python -m src.api.worker <run_dir>
                         ▼
                   existing backend → <run_dir>/backend/{audit,runs}, <run_dir>/artifact.json
```

## 1. First-time setup (local)

```bash
uv venv --python 3.11 .venv                      # or python3.11 -m venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev,ocr,api]"
cd web && npm ci && npx playwright install chromium firefox && cd ..
cp .env.example .env                              # backend AI keys (never shown in the UI)
```

Create users. The password is read from `API_NEW_PASSWORD`, or prompted without echo:

```bash
python -m src.api.users add asha@bank.example   --name "Asha Rao"    --role analyst
python -m src.api.users add vikram@bank.example --name "Vikram Iyer" --role approver
python -m src.api.users add meera@bank.example  --name "Meera Nair"  --role admin
python -m src.api.users list
```
Each command above prompts for a password (at least 10 characters) and needs a real terminal.
From a script, or any shell that cannot prompt (some IDE and agent terminals), pass it on
standard input or in `API_NEW_PASSWORD`. Neither form puts it in your shell history.

PowerShell:

```powershell
$s = Read-Host -AsSecureString "Password"
$env:API_NEW_PASSWORD = [System.Net.NetworkCredential]::new("", $s).Password
.venv\Scripts\python.exe -m src.api.users add you@bank.example --name "Your Name" --role admin
Remove-Item Env:API_NEW_PASSWORD
```

bash (or Git Bash, with `.venv/Scripts/python.exe` on Windows):

```bash
read -rs PW && printf '%s\n' "$PW" | .venv/bin/python -m src.api.users add you@bank.example \
  --name "Your Name" --role admin --password-stdin; unset PW
```

Run it from the repository root, with the same `API_DATA_DIR` (if any) as the server. Check with
`python -m src.api.users list`.

For a demonstration, `python -m scripts.seed_demo_accounts` creates seven demonstration accounts,
one per role (`analyst@vincara.os`, `approver@…`, `admin@…`, `compliance@…`, `risk@…`, `it@…`,
`viewer@…`). Their default passwords are public, so one person could sign all three Gate 2 legs:
set the `VINCARA_PW_*` variables first anywhere that is shared. Accounts that already exist are
left as they are; change a password with `python -m src.api.users add` and the same e-mail.


Roles:
- `analyst`: upload, view and cancel checks.
- `approver`: everything an analyst can do, plus approve or reject suggested changes, except on
  checks they started themselves (maker-checker, enforced in the API).
- `admin`: everything.

## 2. Run

| Command | What it does |
|---|---|
| `make dev` | API and supervisor on :8000 with insecure cookies for plain http, plus the Vite dev server on :5173 (proxying `/api`) |
| `make build && make api` | Production SPA build, served by the API on :8000 |
| `docker compose up --build -d` | `api` + `worker` + `web` (nginx on :8080). Run it as `make docker-up`, which creates `.env` and a development `API_SESSION_SECRET` if missing |
| `make test` | API tests (pytest) and web unit tests (Vitest) |
| `make test-backend` | The existing backend suite, unchanged |
| `make e2e` | Playwright, Chromium and Firefox, over real recorded runs (deterministic) |
| `make e2e-live` | One real run uploaded through the UI (calls the AI service unless the cache is warm) |

Without `make` (Windows PowerShell):

```powershell
$env:API_SECURE_COOKIES="false"; .venv\Scripts\python.exe -m src.api.app
cd web; npm run dev
```

## 3. Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Bind address |
| `API_DATA_DIR` | `storage/api` | Jobs, uploads, sessions, decisions, user-action log |
| `API_USERS_FILE` | `<data_dir>/users.json` | Users with argon2 hashes |
| `API_SESSION_SECRET` | random per process | **Set in production.** HMAC key for session ids at rest |
| `API_SESSION_TTL_MINUTES` | `480` | Session lifetime |
| `API_SECURE_COOKIES` | `true` | `Secure` cookie flag and HSTS. Set `false` only for plain-http local development |
| `API_ALLOWED_ORIGINS` | empty (same origin) | Comma list. Enables CORS with credentials for those origins only |
| `API_MAX_UPLOAD_MB` | `50` | Upload size limit |
| `API_MAX_PAGES` | `300` | Page limit |
| `API_MIN_UPLOAD_BYTES` | `2048` | Same minimum as the backend's `validate_pdf` |
| `API_CONCURRENCY` | `1` | Checks running at once. Others queue, and the UI shows their position |
| `API_RUN_TIMEOUT_MINUTES` | `240` | Hard limit per check |
| `API_HEARTBEAT_TIMEOUT_SECONDS` | `90` | A worker without a heartbeat for this long is ended and marked failed |
| `API_WORKER_START_GRACE_SECONDS` | `180` | Allowance for a cold start (model loading) |
| `API_RUN_SUPERVISOR` | `true` | `false` on the api container when a separate `worker` runs `python -m src.api.supervisor` |
| `API_LOGIN_RATE_PER_MINUTE` | `10` | Per IP and per e-mail |
| `API_UPLOAD_RATE_PER_MINUTE` | `6` | Per user |
| `API_LLM_CACHE_DIR` / `API_OCR_CACHE_DIR` | `storage/llm_cache` / `storage/ocr_cache` | Shared backend caches passed to each worker |
| `API_INGESTION_DB` | `storage/pipeline.db` | Backend ingestion store (shared) |
| `API_REFERENCE_PROFILE` | `data/demo/bank_profile.json` | Bank profile |
| `API_REFERENCE_ACTIVE_OBLIGATIONS` | `data/demo/active_obligations.json` | Requirements already in force |
| `API_POLICY_MODE` | `auto` | `auto`: include the policy only if the local embedding service is reachable. `required`: always include it (a check fails if the service is down). `off`: never include it |
| `API_EMBED_HEALTH_URL` | `http://127.0.0.1:11434/api/tags` | Health URL of that embedding service (Ollama with `bge-m3`) |
| `API_WEB_DIST` | `web/dist` | Built SPA served by the API |
| `API_LOG_JSON` | `true` | Structured JSON logs with `run_id`, `user_id` |
| `API_PYTHON_EXECUTABLE` | the API's interpreter | Interpreter used for worker processes |

**Live rules and the bank policy are not settings.** Every check reads the live rules from the rule
store (`<API_DATA_DIR>/rules.sqlite3`) and the active policy from the policy store
(`<API_DATA_DIR>/policy_store`, filled under Admin → Bank Policies). They are read when the check
starts, and the rules used are copied to the run's `live_rules.json`. `API_REFERENCE_RULES` and
`API_REFERENCE_POLICY_PDF` were removed and are now ignored. A new installation has no rules and no
policy, and every check then says so: import the starting rules once with
`python -m src.mockbank.seed --actor "<name>"`, then upload the policy.

The bank profile and the requirements in force have no store yet, so the two settings above still
default to test data. Point them at the bank's own files.

The backend's own settings (`.env`: AI keys, `OLLAMA_BASE_URL`, …) are read by the worker as
before. Each worker gets its own `STORAGE_DIR=<run_dir>/backend`.

**Policy comparison needs Ollama with `bge-m3`.** This is the backend's requirement
(`run_end_to_end` uses `OllamaLocalEmbedder("bge-m3")` when a policy is given). Without it, checks
run without the policy and the UI shows "Circular ↔ Bank policy: Not checked — the policy comparison
service was not running". It never shows "No differences".

## 4. Health, logs, operations

- `GET /api/health` returns 200 when storage is writable and the supervisor ticked within 10 s,
  and 503 otherwise. It also reports the queued and running counts.
- Logs are one JSON object per line on stdout: requests (method, path, status, ms, user_id), worker
  launches (run_id, pid) and user actions.
- Every user action (login, failed login, upload, start, cancel, decision, logout) is appended to
  `<data_dir>/user_actions.jsonl`, a hash-chained log verified on the Audit screen.
- Decisions go to two places. They are appended to the run's own C6 audit chain through the
  backend's `record_decision_2`, and to `<data_dir>/decisions.jsonl` (hash-chained: who, when,
  note, previous hash).
- A crashed or stuck worker is marked **failed** with a reason: no result, no heartbeat, or over
  the time limit. After an API restart, checks whose worker is gone are marked failed. Live workers
  are re-adopted.
- Back up `storage/` (or the `storage` volume). Run state is files only; there is no separate
  database to migrate.

## 5. Security notes

- Sessions are server-side (SQLite, hashed ids). Cookies are `HttpOnly`, `SameSite=Strict`, and
  `Secure` in production. A CSRF header that must match the session token is required on every
  state-changing call. Sign-in is refused for cross-origin requests.
- Uploads go through these checks, cheapest first:
  - backend `validate_pdf` (`%PDF` magic bytes, minimum size)
  - size limit
  - can it be opened
  - encrypted or not
  - page limit
  - a first-page read

  Files are stored under random names. The original name is display text only, escaped by React.
- Response headers: CSP (`script-src 'self'`, `frame-ancestors 'none'`), `nosniff`,
  `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, HSTS when secure.
- Model, provider, OCR engine and library names, and any value of a `*KEY*`, `*SECRET*` or
  `*TOKEN*` environment variable, are stripped from every API response (`src/api/sanitize.py`).
  The test `test_no_model_provider_library_or_key_names_in_any_response` walks every endpoint.
- Authentication sits behind `AuthProvider` in `src/api/auth.py`. An OIDC provider can replace
  `PasswordFileProvider` without touching routes.
