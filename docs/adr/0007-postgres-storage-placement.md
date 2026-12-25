# ADR 0007 — Postgres Storage Placement & Migration Plan

**Status:** Accepted (schema and migration script prepared; live migration pending hosting decision)  
**Date:** 2026-12-25  
**Author:** Akash S M (`feat/postgres-migration-plan`)

## Context

Today VINCARA OS persists state across local SQLite databases, JSON/JSONL files, and disk caches under `storage/`. To move away from local-disk state without bloating the primary relational database, every artifact needs a deliberate storage home.

This ADR records the approved placement table before any live migration runs. All runtime paths remain on SQLite until the team decides how five developers (none with Docker) each obtain a Postgres instance.

## Placement Table

| Data | Destination | Why |
|---|---|---|
| `storage/api/users.json` | **Postgres** (`users` table) | Auth accounts and Argon2 password hashes belong in a transactional table with unique constraints, not a flat file. Existing password hashes are migrated verbatim. |
| `issues_chain.jsonl` | **Postgres** (`issues_chain` append-only table) | Hash-chained audit log requiring ordered sequences and `BEFORE UPDATE`/`BEFORE DELETE` trigger protection matching `rule_audit`. |
| `decisions.jsonl`, `events.jsonl`, `obligations.jsonl`, `reviews.jsonl`, `user_actions.jsonl` | **Postgres** (indexed tables) | Structured, transactional workflow and audit records that benefit from foreign keys, indexing, and concurrent writes. |
| `runs/<id>/artifact.json` | **Postgres** (`runs.artifact` `JSONB`) | Makes full run outputs queryable across runs (e.g., drift counts, policy hashes, model-family independence flags) instead of opaque files. |
| `rules.sqlite3`, `issues.db`, `demo_users.db`, `sessions.sqlite3`, `audit/*.db`, `policies.sqlite3` | **Postgres** (matching tables) | Direct port of existing SQLite schemas, preserving all immutability triggers and unique partial indexes. |
| Uploaded PDFs (`upload.pdf`, `policy.pdf`) and rendered page PNGs | **Object storage** (MinIO locally / S3-compatible in prod; **not** Postgres) | See detailed reasoning below. Postgres stores only `(object_key, sha256, content_type, size_bytes)`. |
| `storage/llm_cache` and `storage/ocr_cache` | **Mounted cache volume** or dedicated cache store (**not** Postgres) | See detailed reasoning below. |

## Why Uploaded PDFs & Rendered Page Images Are NOT in Postgres

1. **Database bloat & backup cost:** PDFs and rendered PNGs are large immutable binaries. Storing them in `BYTEA` multiplies database size, slows `pg_dump` / point-in-time recovery, and inflates replication lag.
2. **No SQL query value:** Compliance queries filter on `policy_sha256`, `rule_id`, `status`, `clause_id`, and `artifact` JSONB fields — never on raw PDF bytes.
3. **Better serving & integrity:** Object storage serves binaries directly by immutable key and verifies integrity using the `sha256` column recorded in Postgres.

*Note on dependencies:* `boto3` is intentionally **not** added to `pyproject.toml` yet until the team finalises object storage hosting.

## Why `llm_cache` and `ocr_cache` Are NOT in Postgres

1. **Different lifecycle:** Caches are disposable and recomputable. Mixing them into the transactional database causes unbounded growth and forces backups/snapshots to carry data that should be evictable.
2. **Query contention:** Large cached model responses compete with real compliance queries for shared buffers, WAL throughput, and vacuum cycles.
3. **Clean separation:** Keeping caches on a mounted volume (or a separate TTL cache store later) allows wiping or rotating cache entries without risking any audit or rule state.

## Guarantees Preserved in Postgres (`db/postgres/schema.sql`)

Three engine-level guarantees are enforced identically to `src/store/rules.py`:
1. `rule_versions_no_update` — `BEFORE UPDATE` trigger raising an exception.
2. `rule_versions_no_delete` — `BEFORE DELETE` trigger raising an exception.
3. `rule_versions_one_live` — partial `UNIQUE INDEX` on `rule_versions(rule_id) WHERE status = 'live'`.

Additionally, `rule_audit`, `audit_events`, and `issues_chain` each enforce `BEFORE UPDATE` and `BEFORE DELETE` append-only triggers.

## Migration Safety Rules

- `scripts/migrate_to_postgres.py` is driven by `DATABASE_URL`, verifies every hash chain (`rule_audit`, `issues_chain`, and per-run `audit_events`) after migration, and **never deletes any local file**.
- Deleting local files is a separate, manual step performed only after a live migration is verified.
- `src/api/config.py` defaults and `storage/` remain untouched while SQLite is still the active runtime store.

## Open Decision Before Live Migration

How should five team members without Docker each run or access a Postgres database (e.g., per-developer managed free-tier instances, a shared staging database, or local Postgres installers)? No live migration runs until that is decided.
