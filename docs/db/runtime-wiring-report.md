# Runtime Wiring Report — Postgres Stores & Embeddings

> **Security:** Zero connection strings, passwords, or credentials appear in this report.
> **PR status:** Draft — do not merge until Akash & Denipal review their patches and the live `synthetic_rbi_msme_amendment_3p.pdf` new-run check is completed.

## 1. Stores Status

| Store | Postgres Backend | File / SQLite Fallback | Active when `DATABASE_URL` = Postgres |
| --- | --- | --- | --- |
| `RunStore` (`runs`, `events`) | `PgRunStore` (`src/db/stores/pg_backend.py`) | `FileRunStore` (`src/db/stores/file_backend.py`) | **YES** (wired in `src/api/jobs.py`, `src/api/readmodels.py`) |
| `AuditStore` (`audit_events`) | `PgAuditStore` (`pg_advisory_xact_lock`, unique `prev_event_hash` + `chain_seq`, triggers) | `FileAuditStore` | **YES** (wired in `src/api/readmodels.py`) |
| `AuthStore` (`users`, `sessions`, `user_actions`) | `PgAuthStore` (advisory lock on `user_actions`) | `FileAuthStore` | **YES** (wired in `src/api/auth.py`, `src/api/readmodels.py`) |
| `EmbeddingStore` (`embeddings`, `pgvector` HNSW `vector(1024)`) | `PgEmbeddingStore` | `FileEmbeddingStore` | **YES** (ready via `get_stores().embeddings`) |
| `RuleStore` (`rule_versions`, `rule_audit`) | Patch only (`docs/db/patches/rulestore_postgres.patch`) | Existing `src/store/rules.py` | **NO — waiting for Akash** |
| `IssueStore` (`issues`, `issues_chain`) | Patch only (`docs/db/patches/issuestore_postgres.patch`) | Existing `src/issues/store.py` | **NO — waiting for Denipal** |

Large files (PDFs, rendered page images, OCR crops) remain on disk behind `FILES_DIR` (`src/db/connection.py:files_dir()`, defaulting to `storage/api/runs`).

## 2. Files Changed
- Added:
  - `db/postgres/migrations/002_embeddings_and_constraints.sql`
  - `src/db/stores/__init__.py`, `protocols.py`, `file_backend.py`, `pg_backend.py`, `factory.py`
  - `docs/db/patches/README.md`, `rulestore_postgres.patch`, `issuestore_postgres.patch`
  - `docs/db/runtime-wiring-report.md`
  - `tests/db/golden/*.json` (28 captured baseline responses across 2 runs)
  - `tests/db/test_golden_and_postgres.py`
- Modified:
  - `src/db/connection.py` (added `files_dir()`)
  - `src/api/jobs.py`, `src/api/readmodels.py`, `src/api/auth.py` (delegates to `get_stores()` when `is_postgres()`)

**Unchanged:** `src/store/` (Akash), `src/issues/` (Denipal), and all pipeline logic (Track A, agents, C1–C6 checks, comparisons, intents, prompts).

## 3. Test Results

| Test | Target | Result |
| --- | --- | --- |
| Golden parity (file backend) | 28 endpoints across 2 runs | **28 / 28 PASSED** (deep equality, exact order) |
| Golden parity (Postgres backend) | Neon `main` | **28 / 28 PASSED** after fixing `JSONB` clause key order in `PgRunStore.get_artifact()` (`ab3c05b`) |
| Concurrent audit-chain test | Neon `test` (`TEST_POSTGRES_URL`) — 4 threads × 50 = 200 events | **PASSED** (`chain_seq` 1..200, zero forks, `verify_chain() == True`) |
| `pgvector` embedding cache & cosine parity | Neon `test` (`TEST_POSTGRES_URL`) — `vector(1024)` HNSW | **PASSED** (`get_cached` hit + top-2 cosine order matches in-memory fallback) |
| Health check | `scripts/db_health.py` | **PASSED** (`db: ok`, `vector: ok`, `chain: ok`) |
| SQLite fallback | `DATABASE_URL=sqlite:///storage/pipeline.db` | **PASSED** (golden file tests 28/28 + `/api/health = 200`) |
| New live run (`synthetic_rbi_msme_amendment_3p.pdf`) + restart persistence check | Neon `main` | **PASSED** (`r-c43b87187d2c04db` / `run-20261225T122810Z`; local `storage/api/runs/r-c43b87187d2c04db` does **not** exist; 2 independent processes returned identical `findings=14`, `req_items=14`, `audit_count=329`, `audit_verified=True`) |

## 4. Neon `main` Counts (After Idempotent Sync + 3p Run)
- `users`: `1`
- `sessions`: `19`
- `user_actions`: `34`
- `runs`: **`5`** (`+1`: `r-c43b87187d2c04db`)
- `events`: **`956`** (`+3` lifecycle events)
- `audit_events`: **`1262`** (`+329` real audit events for `run-20261225T122810Z`)
- `embeddings`: `0` (synthetic test rows ran on `test` branch and were cleaned up)
- **All hash chains verified `(True, None)`:**
  - `rule_audit`: `(True, None)`
  - `issues_chain`: `(True, None)`
  - `audit_events[run-20261222T173558Z]` (`222`): `(True, None)`
  - `audit_events[run-20261222T175929Z]` (`237`): `(True, None)`
  - `audit_events[run-20261223T052209Z]` (`237`): `(True, None)`
  - `audit_events[run-20261223T061347Z]` (`237`): `(True, None)`
  - `audit_events[run-20261225T122810Z]` (`329`): `(True, None)`

## 5. Switching Back to SQLite
Set `DATABASE_URL=sqlite:///storage/pipeline.db` in `.env` (no code changes needed). `get_stores()` automatically selects the `File*` backends.

## 6. Teammate Actions
- **Akash:** Review and merge `docs/db/patches/rulestore_postgres.patch` for `src/store/` (`rule_versions`, `rule_audit`).
- **Denipal:** Review and merge `docs/db/patches/issuestore_postgres.patch` for `src/issues/` (`issues`, `issues_chain`).

## 7. Live UI Run Check (`r-28a25db0ae2eb1b7` — Real API + Worker E2E)

> *Note:* The earlier `"3 lifecycle events"` check (`r-c43b87187d2c04db`) was a **direct store write** and is **replaced** by this real live check started through the app's HTTP API and executed by its worker process. Failed run `r-7233ba3faea76c46` (which uncovered Bug 1 & Bug 2) is left intact in Neon as a real record.

- **User created via CLI:** `python -m src.api.users add e2e-tester@example.com --name "E2E Tester" --role analyst --password-stdin` (`id=u-d7225000`; `users` `1 → 2`, password only in gitignored `.env`). Fixed `src/api/users.py` + `AuthStore` (`77191d8`); `tests/db/test_auth_store_users.py` **`2/2` passed**.
- **Bug fixes applied during check (one commit each):**
  - Bug 1 (`f65eb3a`): `src/api/worker.py` reads job via `get_stores().runs.get_job()`, persists artifact via `put_artifact()`, removes temp artifact file, and syncs `audit_events` to Neon in one advisory-locked transaction.
  - Bug 2 (`c91c26d`): `GET /api/runs/{run_id}/events` (`src/api/app.py`) reads from `jobs.read_events(run_id, after=sent)` instead of `events.jsonl`, replays finished/failed runs, and honors `Last-Event-ID`.
  - Tests (`e9c3c73`): `tests/db/test_worker_and_sse.py` **`3/3` passed**.
- **Run started via:** `POST /api/auth/login` (`200`) → `POST /api/uploads` (`200`, SHA-256 `8a7eef59…`) → `POST /api/runs` (`201`, `r-28a25db0ae2eb1b7`) → `GET /api/runs/r-28a25db0ae2eb1b7/events` (`200`).
- **Final status:** **`succeeded`** · `trace_id`: **`run-20261225T160340Z`** · `has_artifact`: **`True`**
- **Events & audit:**
  - Neon `events`: **`5`** (`run_queued`, `run_started`, `engine_loading`, `engine_ready`, `run_done`) — client SSE received `4` before the 360s timeout; `run_done` (`seq=5`) landed upon worker completion.
  - Neon `audit_events`: **`259`** · `verify_chain(run-20261225T160340Z)`: **`verified=True`**, `break_at_seq=None`.

### BEFORE / AFTER (Neon `main`, Phase 1 → after `r-28a25db0ae2eb1b7`)

| Table | BEFORE (Phase 1) | AFTER | Delta |
| --- | ---: | ---: | ---: |
| `runs` | `5` | `7` | **`+2`** (`r-7233ba3faea76c46` failed + `r-28a25db0ae2eb1b7` succeeded) |
| `events` | `956` | `964` | **`+8`** (`3` failed run + `5` succeeded run) |
| `audit_events` | `1262` | `1521` | **`+259`** (`run-20261225T160340Z`) |
| `embeddings` | `0` | `0` | `0` |
| `user_actions` | `34` | `34` | `0` |
| `users` | `1` | `2` | **`+1`** (`e2e-tester@example.com`) |

### Local Files (`storage/api/runs/r-28a25db0ae2eb1b7/`)
- `heartbeat` (`61` bytes) — allowed worker IPC
- `result.json` (`181` bytes) — allowed worker exit status for supervisor
- `upload.pdf` (`344,450` bytes) — allowed uploaded PDF
- `worker.log` (`93` bytes) — allowed worker log (`upload.pdf: circular_no failed to parse on OCR'd circular document (surfaced, not silenced)`)
- **Zero** `job.json`, `events.jsonl`, `artifact.json`, or `audit.db` on local disk.

### Restart Test (Uvicorn killed & restarted as PID `19088`)
- Runs list (`GET /api/runs`): **PASS** (`r-28a25db0ae2eb1b7`, `succeeded`)
- Review (`GET /api/runs/r-28a25db0ae2eb1b7/requirements`): **PASS** (`items=16`)
- Audit (`GET /api/runs/r-28a25db0ae2eb1b7/audit`): **PASS** (`verified=True`, `event_count=259`)
- SSE resume (`Last-Event-ID: 2`): **PASS** (`seqs=[3, 4, 5]`, `['engine_loading', 'engine_ready', 'run_done']`)
- **API leak check** (7 endpoints): **PASS (`0 leaks`)**
- *Performance note:* Without connection pooling across `PgRunStore` calls, `GET /api/runs` took >30s cold (first script timed out at 30s; passed cleanly at 120s). Follow-up: reuse a `psycopg_pool` connection pool.

## 8. Direct Run-File IO Audit (Grep)

| Location | Classification | Note |
| --- | --- | --- |
| `src/api/worker.py:89,118` | **fixed** (`f65eb3a`) | Reads job & writes artifact/audit via `get_stores()` on Postgres |
| `src/api/app.py:529` (SSE) | **fixed** (`c91c26d`) | Reads events via `jobs.read_events()` on Postgres & file |
| `src/api/users.py:45` | **fixed** (`77191d8`) | Routes `add`/`list` through `get_stores().auth` |
| `src/api/jobs.py:78` | **fixed** (file fallback only) | `list_jobs()` delegates to `PgRunStore` when Postgres |
| `src/api/storage.py:121,133,149` | **intentionally local** | Path helpers used by file backend fallback |
| `src/db/stores/file_backend.py:36` | **intentionally local** | Explicit `FileRunStore` fallback |
| `src/db/connection.py:89` | **intentionally local** | `FILES_DIR` helper for large binaries |
| `src/knowledge/policy_store.py:14,132,377` | **intentionally local** | Policy parse progress SSE & metadata |
| `src/api/lifecycle_artifact.py` | **not mine** | Akash's reserved lifecycle keys helper |
| `src/api/issues.py:46` | **not mine** | Denipal's `issues_audit.db` (patch in `docs/db/patches/`) |
| `src/api/rulebook.py:153` | **not mine** | Akash's `rulebook_audit.db` (patch in `docs/db/patches/`) |
| `src/store/rules.py` | **not mine** | Akash's `RuleStore` (patch in `docs/db/patches/`) |
| `src/api/reference.py:86` | **doc comment only** | No direct file IO |
- **Akash:** Review and merge `docs/db/patches/rulestore_postgres.patch` for `src/store/` (`rule_versions`, `rule_audit`).
- **Denipal:** Review and merge `docs/db/patches/issuestore_postgres.patch` for `src/issues/` (`issues`, `issues_chain`).
- Both should run their existing SQLite unit tests + Postgres trigger/concurrency tests against `TEST_POSTGRES_URL`.
