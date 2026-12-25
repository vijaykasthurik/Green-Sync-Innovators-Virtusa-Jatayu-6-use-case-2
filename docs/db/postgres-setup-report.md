# Neon Postgres Setup Report

> **Security:** No connection strings, passwords, or tokens appear in this report.

## 1. Neon Project & Region
- **Project name:** `gsi-jatayu-uc2`
- **Project ID:** `plain-dew-47405138` (stored in gitignored `.env` as `NEON_PROJECT_ID`)
- **Region:** `aws-ap-southeast-1`
- **Branches:** `main` (`DATABASE_URL`, pooled, `sslmode=require`) and `test` (`TEST_POSTGRES_URL`, pooled, `sslmode=require`)
- **CLI version:** `neonctl 9.23.0` (`node v23.3.0`)
- **CLI flag notes:** No flags differed from the prompt (`projects create --name ... --region-id ... --output json`, `branches create --project-id ... --name test`, `connection-string <branch> --pooled --project-id ...`).

## 2. Local Backup & Source Data
- `storage/pipeline.db` was **not present** in this repository checkout, so there was no `pipeline.db` file to copy into `storage/backup/`.
- `storage/backup/` was created.
- Migration ran **read-only** from `storage/api/` (`local_files_deleted: false`). No local file was deleted or modified.

## 3. Drivers & Connection Layer
- Installed extra: `pip install -e ".[postgres]"` (`psycopg 3.3.11`, `pgvector 0.5.1`).
- Note: `pgvector 0.5.1` does not expose `pgvector.__version__`; version was confirmed via `importlib.metadata.version("pgvector")`.
- Added `src/db/__init__.py` and `src/db/connection.py`:
  - `mask_url()` redacts URLs to `postgresql://***` / `sqlite:///***`.
  - `connect_postgres_with_retry()` uses backoff retries `(1.0, 3.0, 6.0)` seconds for idle free-tier databases.
  - `make_engine()` sets `pool_pre_ping=True` for Postgres (`postgresql+psycopg://`) and preserves existing SQLite behavior when `DATABASE_URL` starts with `sqlite:`.
- Updated `src/api/worker.py`: only sets SQLite `DATABASE_URL` when unset or already starting with `sqlite:`.
- Grepped `src/` for `127.0.0.1:5432|localhost:5432|sqlite:///`:
  - `src/api/worker.py:95` — fixed as noted above.
  - `src/audit/c6.py:43-44`, `src/docintel/api.py:436-437`, `src/ingestion/watcher.py:59-60` — URL-prefix stripping helpers for SQLite only (unchanged).
  - `src/contracts/settings.py:21`, `src/ingestion/config.py:19` — default config values (unchanged).

## 4. Schema & Migration (`main` and `test`)
- Enabled `CREATE EXTENSION IF NOT EXISTS vector;` on both `main` and `test` (`pgvector` server version **`0.8.7`**).
- Applied `db/postgres/schema.sql` separately (never at app startup) to both branches: **15 tables** created (`audit_events`, `decisions`, `demo_users`, `events`, `issues`, `issues_chain`, `obligations`, `policies`, `reviews`, `rule_audit`, `rule_versions`, `runs`, `sessions`, `user_actions`, `users`).
- Ran `scripts/migrate_to_postgres.py` from `storage/api/` into `DATABASE_URL` (`main`): completed with `chains_verified: true`, `local_files_deleted: false`.

## 5. Verification

### Row-Count Comparison (`storage/api` vs Neon `main`)

| Table | Local | Postgres | Match |
| --- | ---: | ---: | --- |
| `audit_events` | 933 | 933 | YES |
| `decisions` | 0 | 0 | YES |
| `demo_users` | 0 | 0 | YES |
| `events` | 953 | 953 | YES |
| `issues` | 0 | 0 | YES |
| `issues_chain` | 0 | 0 | YES |
| `obligations` | 0 | 0 | YES |
| `policies` | 0 | 0 | YES |
| `reviews` | 0 | 0 | YES |
| `rule_audit` | 0 | 0 | YES |
| `rule_versions` | 0 | 0 | YES |
| `runs` | 4 | 4 | YES |
| `sessions` | 19 | 19 | YES |
| `user_actions` | 34 | 34 | YES |
| `users` | 1 | 1 | YES |

### Hash-Chain Verification (on Neon `main`)
- `rule_audit` (0 rows): `ok=True`
- `issues_chain` (0 rows): `ok=True`
- `audit_events[run-20261222T173558Z]` (222 rows): `ok=True`
- `audit_events[run-20261222T175929Z]` (237 rows): `ok=True`
- `audit_events[run-20261223T052209Z]` (237 rows): `ok=True`
- `audit_events[run-20261223T061347Z]` (237 rows): `ok=True`

### pgvector Check
- Extension `vector` version `0.8.7` enabled on both `main` and `test`.
- Smoke test inside a rolled-back transaction (`TEMP TABLE` with `vector(3)`): `dims=3`, cosine distance `<=>` returned `top_match_id=1`, `dist=0.0`.

### Trigger Tests (Neon `test` branch only)
- `pytest tests/test_store/test_postgres_schema.py -q` with `TEST_POSTGRES_URL` from `.env`: **6 passed in 1.40s**.

### Health Check & Code Quality
- `python scripts/db_health.py`:
  - `db: ok`
  - `vector: ok`
  - `chain: ok`
  - (No URL printed.)
- `ruff check src/db/__init__.py src/db/connection.py src/api/worker.py scripts/db_health.py`: `All checks passed!`

### App Smoke Test (`DATABASE_URL` = Neon Postgres)
- **Verified:** `src.db.connection.make_engine()` executed `SELECT 1` -> `1`.
- **Verified:** FastAPI backend (`uvicorn src.api.app:app`) started cleanly with `DATABASE_URL` pointing to Neon Postgres; `GET /api/health` returned `200 {"ok":true,"storage_writable":true,"worker_supervisor_alive":true,"queued":0,"running":0}`.
- **Not run:** Full browser walkthrough across Command Center / Review / Audit and a new live pipeline run of `test-data/synthetic_rbi_msme_amendment_3p.pdf` (that file is not present in this checkout).

## 6. Files Changed
- Added: `src/db/__init__.py`, `src/db/connection.py`, `scripts/db_health.py`, `docs/db/CONNECT.md`, `docs/db/postgres-setup-report.md`
- Modified: `.env.example`, `src/api/worker.py`

## 7. Switching Back to SQLite
Set only `DATABASE_URL=sqlite:///storage/pipeline.db` in `.env` (the commented backup line `# DATABASE_URL_SQLITE=sqlite:///storage/pipeline.db` is preserved in `.env`). No code changes are required.
