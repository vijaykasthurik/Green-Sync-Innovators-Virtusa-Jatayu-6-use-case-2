# Runtime Wiring Plan — Moving `storage/api/` to Neon Postgres

> **Status:** Plan only. No runtime code changes are part of PR #42.
> **Scope of PR #42:** Infrastructure + schema + one-time read-only migration (`scripts/migrate_to_postgres.py`) + `src/db/connection.py` + `scripts/db_health.py`.
> **Rule:** Never store raw provider names or model identifiers in `embeddings.model_alias` or UI/audit payloads — use neutral aliases (e.g. `embed_primary`).

---

## 1. Current State Map

Every module in `src/` that reads or writes local files or SQLite under `storage/` today:

| Module | Owner | What it stores | File / path today | Read / Write | How often |
| --- | --- | --- | --- | --- | --- |
| `src/api/studio.py` | Vijay | Run artifacts, review decisions, studio views | `storage/api/runs/<id>/artifact.json`, `storage/api/reviews.jsonl` | Read + Write | Every UI load & review action |
| `src/api/jobs.py` | Vijay | Job state & single-writer SSE event stream | `storage/api/runs/<id>/job.json`, `storage/api/runs/<id>/events.jsonl` | Read + Write | Continuous during every run |
| `src/api/storage.py` | Vijay | Run directory paths (`artifact.json`, `events.jsonl`, `upload.pdf`) | `storage/api/runs/<id>/` | Read + Write | Every API request for a run |
| `src/api/auth.py` | Vijay | Accounts (password hashes) & active sessions | `storage/api/users.json`, `storage/api/sessions.sqlite3` | Read + Write | Every sign-in & authenticated request |
| `src/api/worker.py` | Vijay | Pipeline worker output & `DATABASE_URL` env guard | `storage/api/runs/<id>/artifact.json`, `backend/` | Write | Once per analysis run |
| `src/api/audit_reader.py` | Vijay | Read-only C6 audit tailing for SSE & Audit view | `storage/api/runs/<id>/backend/audit/*.db` | Read | Continuous during run & Audit tab |
| `src/api/readmodels.py` | Vijay | Append-only decision & user-action logs | `storage/api/decisions.jsonl`, `storage/api/user_actions.jsonl` | Read + Write | Every decision / user action |
| `src/api/decisions.py` | Vijay | Maker/checker decisions log | `storage/api/decisions.jsonl` | Write | Every decision action |
| `src/api/issues.py` & `src/issues/store.py` | Denipal / shared | Issues & append-only issue hash chain | `storage/api/issues.db`, `storage/api/issues_chain.jsonl` | Read + Write | Every issue report / action |
| `src/api/lifecycle.py`, `src/api/rulebook.py`, `src/api/rules.py` | Akash | Rule lifecycle endpoints calling `RuleStore` | `storage/api/rules.sqlite3` | Read + Write | Every rule draft / promote / rollback |
| `src/store/rules.py` | Akash | Append-only rule versions & hash-chained `rule_audit` | `storage/api/rules.sqlite3` | Read + Write | Every rule state change & audit read |
| `src/rulebook/store.py` | Akash | Rulebook persistence | SQLite DB path passed by caller | Read + Write | Every rulebook action |
| `src/audit/c6.py` | Shared | Per-run append-only C6 hash-chained `audit_events` | `storage/api/runs/<id>/backend/audit/*.db` | Read + Write | Every pipeline/agent/check step |
| `src/api/policies.py` & `src/knowledge/policy_store.py` | Shared | Versioned bank policy registry, clauses, events, index | `storage/api/policy_store/` (`policies.sqlite3`, `index.sqlite3`, `events.jsonl`) | Read + Write | On policy upload & every run lookup |
| `src/knowledge/index.py` | Shared | Clause text + JSON-serialized float embeddings | `index.sqlite3` (`embedding_json`) | Read + Write | On policy index build & comparison retrieval |
| `src/api/users_demo.py` & `src/users/store.py` | Shared | Demo borrower accounts for cohort/rollback demo | `storage/api/demo_users.db` | Read + Write | Startup seed & `/api/demo/users` |
| `src/api/lifecycle_artifact.py` | Akash | Copies reserved lifecycle keys into run artifact | `storage/api/runs/<id>/artifact.json` | Write | After lifecycle events |
| `src/rollout/summary.py`, `src/mockbank/seed.py`, `src/shadow/service.py` | Denipal / Akash | Rollout summary, baseline seeding, shadow lookup | `storage/api/rules.sqlite3`, `audit_events` | Read / Seed | Seed, shadow, dashboard |

*(18 module rows mapped from `git grep` across `src/`.)*

---

## 2. Target Postgres Design

Reuse all **15 existing tables** in `db/postgres/schema.sql`, and add **1 new table** (`embeddings`) for `pgvector` (**16 tables total**):

| Item | Target Postgres Table | Existing or New | Notes |
| --- | --- | --- | --- |
| Run artifacts & metadata | `runs` (`artifact JSONB`, `job_meta JSONB`) | Existing | Keyed by `run_id`; GIN index on `artifact` |
| SSE run events | `events` (`payload JSONB`) | Existing | Ordered by `(run_id, seq)` |
| Per-run C6 audit log | `audit_events` | Existing | Trigger-protected append-only; indexed by `(trace_id, seq)` |
| Users & password hashes | `users` | Existing | Replaces `users.json`; hashes preserved verbatim |
| Sessions | `sessions` | Existing | Replaces `sessions.sqlite3` |
| Demo borrowers | `demo_users` | Existing | Replaces `demo_users.db` |
| Rule versions | `rule_versions` | Existing | Append-only triggers + unique partial index on `status = 'live'` |
| Rule audit chain | `rule_audit` | Existing | Trigger-protected append-only hash chain |
| Issues | `issues` | Existing | Replaces `issues.db` |
| Issues hash chain | `issues_chain` (`payload JSONB`) | Existing | Trigger-protected append-only hash chain |
| Decisions log | `decisions` (`payload JSONB`) | Existing | Replaces `decisions.jsonl` |
| Obligations log | `obligations` (`payload JSONB`) | Existing | Replaces `obligations.jsonl` |
| Reviews log | `reviews` (`payload JSONB`) | Existing | Replaces `reviews.jsonl` |
| User actions log | `user_actions` (`payload JSONB`) | Existing | Replaces `user_actions.jsonl` |
| Versioned bank policies | `policies` | Existing | Metadata & `object_key` only; PDF stays in object storage / disk |
| Policy/rule/obligation embeddings | `embeddings` | **New** | `pgvector` table (schema below) |

### New Table: `embeddings` (`pgvector`)

```sql
CREATE TABLE IF NOT EXISTS embeddings (
  id          BIGSERIAL PRIMARY KEY,
  source_type TEXT NOT NULL CHECK (source_type IN ('policy', 'rule', 'obligation')),
  source_id   TEXT NOT NULL,
  text_hash   TEXT NOT NULL,
  embedding   vector(1024) NOT NULL,  -- confirm exact dim from active embedder at index time
  model_alias TEXT NOT NULL,          -- neutral alias only (e.g. 'embed_primary'), never provider name
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (source_type, source_id, text_hash, model_alias)
);
```

- **Index choice: `HNSW` (`vector_cosine_ops`)** over `IVFFlat`:
  - Works well even when the table starts small or empty (no separate training step required like `IVFFlat`).
  - Handles incremental inserts (new policy uploads and new rules) without periodic centroid retraining.
  - Lower maintenance on a managed free-tier Postgres database (Neon).
  - Query must always filter `WHERE model_alias = %s` so vectors from different embedder aliases are never mixed.

---

## 3. Storage Interface

Introduce thin repository interfaces under `src/db/stores/` selected by `DATABASE_URL` (`sqlite:` vs `postgres://` / `postgresql://`). Code above the interface stays unchanged, and SQLite/files remain the local fallback:

| Interface | Methods (minimal) | File / SQLite Backend | Postgres Backend |
| --- | --- | --- | --- |
| `RunStore` | `create_run`, `get_job`, `put_artifact`, `get_artifact`, `append_event`, `list_events` | `storage/api/runs/<id>/` | `runs`, `events` |
| `RuleStore` | existing public surface (`src/store/rules.py`: `create_draft`, `set_status`, `promote_candidate`, `set_share`, `rollback_live`, `verify_audit_chain`, ...) | `rules.sqlite3` | `rule_versions`, `rule_audit` |
| `AuditStore` | `append`, `read_since`, `verify_chain` | `backend/audit/*.db` | `audit_events` |
| `IssueStore` | `create`, `list`, `action`, `verify_chain` | `issues.db` + `issues_chain.jsonl` | `issues`, `issues_chain` |
| `AuthStore` | `get_user`, `list_users`, `create_session`, `get_session`, `delete_session` | `users.json` + `sessions.sqlite3` | `users`, `sessions` |
| `EmbeddingStore` | `upsert_batch`, `search_cosine(vector, source_type, model_alias, top_k)` | `index.sqlite3` (`embedding_json`) | `embeddings` (`pgvector` HNSW) |

Factory helper in `src/db/factory.py` inspects `is_postgres()` from `src/db/connection.py` once at startup.

---

## 4. Audit Chain Safety

Hash-chain integrity is the core guarantee of this system. On Postgres:

1. **Single transaction per append:** reading `prev_hash`, computing `hash`, and `INSERT` happen inside one transaction.
2. **Serialization lock per chain:**
   - For `rule_audit` and `issues_chain`: acquire `pg_advisory_xact_lock(hashtext('<chain_name>'))` at the start of the transaction.
   - For `audit_events`: acquire `pg_advisory_xact_lock(hashtext('audit_events:' || trace_id))` so different runs can append in parallel while a single run's chain stays strictly linear.
3. **Unique ordering per chain:** add a per-chain sequence column (e.g. `chain_seq`) or enforce `UNIQUE (trace_id, prev_event_hash)` for `audit_events` and `UNIQUE (prev_hash)` for `rule_audit` / `issues_chain` as a belt-and-suspenders DB constraint against forks.
4. **Database triggers:** existing `*_no_update` and `*_no_delete` triggers stay enabled (already verified `6/6` on Neon `test`).
5. **Byte-identical `verify_chain()`:** reuse the exact canonical JSON serialization (`sort_keys=True, separators=(",", ":")`) and SHA-256 computation shared between SQLite and Postgres. Read rows ordered strictly by `seq ASC`, and verify every link from `GENESIS`.

---

## 5. Large Files & Hosting Note

| Data type | Storage location | Stored in Postgres |
| --- | --- | --- |
| Uploaded circular PDFs (`upload.pdf`) | Object storage (S3-compatible / R2 / MinIO) | `runs.pdf_object_key`, `runs.pdf_sha256` |
| Bank policy PDFs | Object storage | `policies.object_key`, `policies.sha256` |
| Rendered page images & OCR crops | Object storage (or regenerable cache) | Key/path metadata only |
| `llm_cache` / `ocr_cache` | Ephemeral local disk / cache volume (never Postgres) | Nothing |

**Hosting note:** Free/ephemeral app hosts wipe local disk on restart/redeploy. Therefore, **metadata, JSONB artifacts, rules, users, and audit chains live in Neon Postgres**, while **PDFs and rendered page images must move to S3-compatible object storage** (keeping only the object key and SHA-256 in Postgres) before production hosting. Until object storage is selected, local disk can be used for dev only and must be documented as non-persistent.

---

## 6. Order of Work (Small, Independently Testable PRs)

| Step | PR Scope | Owner | Effort | Dependency |
| --- | --- | --- | --- | --- |
| 1 | `src/db/factory.py` + interface protocols (`RunStore`, `AuditStore`, `RuleStore`, `IssueStore`, `AuthStore`, `EmbeddingStore`) | Vijay + Akash | S | PR #42 |
| 2 | `AuthStore` (`users`, `sessions`) + `demo_users` Postgres backend | Vijay | S | Step 1 |
| 3 | `AuditStore` (`audit_events` + advisory lock + `verify_chain` parity) | Shared (Akash reviews) | M | Step 1 |
| 4 | `RuleStore` Postgres backend (`rule_versions`, `rule_audit`, all triggers & role checks) | **Akash decides & owns** (`src/store/`) | L | Step 1, Step 3 |
| 5 | `IssueStore` Postgres backend (`issues`, `issues_chain`) | Denipal / Akash | M | Step 1, Step 3 |
| 6 | `RunStore` Postgres backend (`runs`, `events`, `decisions`, `reviews`, `user_actions`) | Vijay | L | Step 1, Step 3 |
| 7 | `EmbeddingStore` (`embeddings` `pgvector` table + HNSW index + `policy_store` wiring) | Shared | M | Step 1 |
| 8 | Object storage adapter for PDFs & page images (after provider decision) | Vijay / team | M | Step 6, Step 7 |
| 9 | Full end-to-end verification on Neon (`synthetic_rbi_msme_amendment_3p.pdf`), restart check, switch `DATABASE_URL` default decision | All | S | Steps 2–7 |

*Anything under `src/store/` requires Akash's decision and review.*

---

## 7. Tests per Step

Every step PR must carry:
1. **Golden-response comparison:** hit the exact same API endpoints against the file/SQLite backend and the Postgres backend (`TEST_POSTGRES_URL`) and assert identical JSON responses (ignoring timestamps/auto-IDs where expected).
2. **Chain verification:** call `verify_chain()` after writes and assert `ok=True`; tamper test fails loudly.
3. **New-run test (Step 6 & 9):** run an analysis with `DATABASE_URL` pointing at Neon Postgres and verify `runs`, `events`, and `audit_events` rows are written to Postgres — not `storage/api/`.
4. **Restart-persistence test (Step 6 & 9):** restart the backend process, reopen the new run via API and UI, and confirm all counts match.
5. **Concurrent-write test (Steps 3, 4, 5):** spawn parallel threads appending to the same chain (`rule_audit`, `issues_chain`, `audit_events[trace_id]`) and assert zero forks and `verify_chain() == True`.
6. **Fallback test:** confirm `DATABASE_URL=sqlite:///storage/pipeline.db` still boots and passes `/api/health = 200` and existing SQLite test suite.

---

## 8. Risks & Rollback

| Risk | Impact | Mitigation |
| --- | --- | --- |
| **Audit chain fork under concurrent writes** | Broken tamper evidence (highest risk) | `pg_advisory_xact_lock` per chain + unique `prev_hash` constraint + concurrent-write test |
| **Neon free-tier cold start / sleep** | First query after idle times out | `pool_pre_ping=True` + retry backoff `(1s, 3s, 6s)` already in `src/db/connection.py` |
| **Schema / trigger drift between SQLite and Postgres** | Silent behavioral mismatch | Golden-response tests run against both backends |
| **Dimension mismatch in `embeddings`** | Insert/query failure on `pgvector` | Verify vector dim at index startup; filter strictly by `model_alias` |
| **Local disk wiped on hosted deploy** | Missing PDFs / page previews | Move PDFs/images to object storage (Step 8) |

**Rollback:** Because the file/SQLite backend remains intact behind the storage interface, rolling back a deployment requires **changing only `DATABASE_URL`** back to `sqlite:///storage/pipeline.db` (and never deleting local backup files until the Postgres migration is proven in production).
