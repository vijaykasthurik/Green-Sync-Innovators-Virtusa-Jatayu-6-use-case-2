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
- Both should run their existing SQLite unit tests + Postgres trigger/concurrency tests against `TEST_POSTGRES_URL`.
