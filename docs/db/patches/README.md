# Teammate Postgres Patches (DO NOT AUTO-APPLY)

Per project ownership boundaries, `src/store/` (Akash) and `src/issues/` (Denipal) were **not** edited on `feat/runtime-postgres`. The app continues using their existing SQLite/JSONL storage until each owner reviews and merges their patch.

## Files in this folder

| File | Owner | Tables used | Purpose |
| --- | --- | --- | --- |
| `rulestore_postgres.patch` | Akash | `rule_versions`, `rule_audit` | Reference Postgres implementation sketch using `pg_advisory_xact_lock(hashtext('rule_audit'))`, preserving append-only triggers, `rule_versions_one_live`, role checks, and `verify_audit_chain()` |
| `issuestore_postgres.patch` | Denipal | `issues`, `issues_chain` | Reference Postgres implementation sketch using `pg_advisory_xact_lock(hashtext('issues_chain'))`, preserving append-only hash-chain linkage and status checks |

## How to apply & test

1. Review the patch file alongside your current store.
2. Adapt/apply onto your branch (`feat/rule-store-postgres` / `feat/issue-store-postgres`).
3. Run your existing unit tests against SQLite to confirm fallback stays green.
4. Run Postgres trigger & concurrency tests against `TEST_POSTGRES_URL`:
   - `pytest tests/test_store/test_postgres_schema.py -q`
   - Concurrent append test asserting `verify_audit_chain() == True` / `verify_chain() == True` with zero forks.
5. Wire into `src/db/stores/factory.py` (`get_stores()`).
