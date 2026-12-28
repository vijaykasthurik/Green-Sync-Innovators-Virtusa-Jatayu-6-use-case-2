# Cloud Run Switch Runbook: Neon to Cloud SQL (`vincara-db`)

No passwords, API keys, or full database addresses appear in this document.

## 1. Current Verified State (28 December 2026)

| Item | Verified Value |
|---|---|
| GCP service project | `project-01a42d0a-7ae3-4bc7-95c` |
| Cloud Run service / region | `vincara-api` / `asia-southeast1` |
| Live revision (rollback target) | `vincara-api-00008-qdf` (created `2026-12-28T01:19:33Z`) |
| Live URL | `https://vincara-api-rm3caiqrqa-as.a.run.app` |
| Runtime service account | `vincara-run@project-01a42d0a-7ae3-4bc7-95c.iam.gserviceaccount.com` |
| Cloud SQL project / instance | `vincara-db` / `vincara-db` (PostgreSQL 18) |
| Cloud SQL connection name | `vincara-db:asia-southeast1:vincara-db` |
| IAM binding | `roles/cloudsql.client` already granted to `vincara-run@...` on project `vincara-db` |
| Cloud SQL attached to live revision? | **No** (`cloudbuild.yaml` on `feat/cloud-sql` adds `--set-cloudsql-instances`) |
| `DATABASE_URL` secret versions | Version `1` only (`enabled`, created `2026-12-27T20:17:51` — old Neon) |
| Container Postgres packages | `docker/requirements.lock` already includes `pgvector==0.5.1`, `psycopg==3.3.11`, `psycopg-binary==3.3.11`, `psycopg-pool==3.3.4` |
| `db/postgres/` in Docker image? | **No** (`docker/api.Dockerfile` does not copy `db/postgres/`; migrations must be applied through the Auth Proxy before switching) |
| Production DB `vincara` | 23 tables (`schema.sql` + `002`–`008`), 42 policies (41 active, 1 withdrawn), 1,442 clauses, 1,442 `embed_secondary` vectors, 3 users (`admin`, `analyst`, `approver`), 0 runs, **92 live rules** (`3` `Akash` + `89` `corpus-seed`, `rule_audit` verified with 184 events). **Still needs `009_append_only_logs_and_blobs.sql` before switch.** |
| Test DB `vincara_test` | 24 tables (`schema.sql` + `002`–`009`); all Postgres suites passed |

## 2. Cloud Run Runtime Configuration (`cloudbuild.yaml`)

### Scaling and Compute
- `--platform=managed`, `--region=asia-southeast1`, `--port=8080`
- `--memory=4Gi`, `--cpu=2`, `--execution-environment=gen2`, `--no-cpu-throttling`
- `--min-instances=1`, `--max-instances=1`, `--concurrency=80`, `--timeout=3600`
- `--startup-probe=httpGet.path=/api/health,httpGet.port=8080,periodSeconds=10,timeoutSeconds=5,failureThreshold=24`
- `--service-account=vincara-run@project-01a42d0a-7ae3-4bc7-95c.iam.gserviceaccount.com`
- `--allow-unauthenticated`

### Cloud SQL Attachment
- Substitution: `_CLOUDSQL_INSTANCE: vincara-db:asia-southeast1:vincara-db`
- Deploy flag: `--set-cloudsql-instances=${_CLOUDSQL_INSTANCE}`
- Cloud Run secret shape for `DATABASE_URL` (version 2, Unix socket — no `sslmode=require`):
  ```
  postgresql://vincara_app:<URL_ENCODED_PASSWORD>@/vincara?host=/cloudsql/vincara-db:asia-southeast1:vincara-db
  ```
  Percent-encode reserved characters in the password before adding the secret version.

### Environment Variables (`--set-env-vars`)
| Variable | Value | Purpose |
|---|---|---|
| `ENV` | `production` | Disables demo borrower DB seeding (`demo_users.db`) on startup |
| `API_DATA_DIR` | `/app/storage/api` | Local working directory synced with `STATE_BUCKET` |
| `API_LLM_CACHE_DIR` | `/app/storage/llm_cache` | Worker LLM cache path (unused while `LLM_CACHE=0`) |
| `API_OCR_CACHE_DIR` | `/app/storage/ocr_cache` | Worker OCR cache path |
| `API_INGESTION_DB` | `/app/storage/pipeline.db` | Fallback ingestion DB path when Postgres is unset |
| `API_SECURE_COOKIES` | `true` | HTTPS-only session cookies |
| `API_CONCURRENCY` | `1` | Single active worker per container |
| `API_MAX_UPLOAD_MB` | `30` | Upload cap |
| `LLM_CACHE` | `0` | Disable LLM response cache on Cloud Run |
| `FORWARDED_ALLOW_IPS` | `*` | Trust Cloud Run proxy headers |
| `STATE_BUCKET` | `project-01a42d0a-7ae3-4bc7-95c-vincara-state` | GCS snapshot sync (`scripts/storage_sync.py`) |

Note: `TEST_POSTGRES_URL` must **never** be set on Cloud Run.

### Secret Manager Secret Names (`--set-secrets`, all 13 exist in `project-01a42d0a-7ae3-4bc7-95c`)
- `A2A_BEARER_TOKEN:latest`
- `API_SESSION_SECRET:latest`
- `BEDROCK_API_KEY_1:latest` .. `BEDROCK_API_KEY_5:latest`
- `DATABASE_URL:latest` *(currently version `1` = Neon; switch adds version `2` = Cloud SQL)*
- `NVIDIA_API_KEY:latest`
- `TYPHOON_API_KEY_1:latest` .. `TYPHOON_API_KEY_4:latest`

*(Never run `scripts/gcp_push_secrets.py`; it would overwrite the Cloud Run socket URL with the laptop proxy URL.)*

## 3. Migration Order (Must Run Before Switching)

On a **brand-new empty** Postgres database, `python scripts/apply_schema.py --expect-host 127.0.0.1` applies all files in one transaction and checks `EXPECTED_TABLES = 23`:

1. `db/postgres/schema.sql` (core tables + `audit_events`, `issues`, `issues_chain`, `users`, `sessions`, `runs`, `events`, `user_actions`, `rule_versions`, `rule_audit`)
2. `db/postgres/migrations/002_embeddings_and_constraints.sql` (`CREATE EXTENSION vector`, `vector(1024)` + HNSW index, constraints)
3. `db/postgres/migrations/003_embeddings_dim.sql`
4. `db/postgres/migrations/004_perf_indexes.sql`
5. `db/postgres/migrations/005_policy_cache.sql`
6. `db/postgres/migrations/006_rule_versions_finding_id.sql`
7. `db/postgres/migrations/007_rule_versions_row_seq.sql`
8. `db/postgres/migrations/008_lifecycle_and_rulebook.sql` (`scorings`, `gate2_signatures`, `shadow_evaluations`, `served_decisions` with append-only `BEFORE UPDATE`/`BEFORE DELETE` triggers + `rulebook_entries`, `rulebook_updates`)
9. `db/postgres/migrations/009_append_only_logs_and_blobs.sql` (append-only triggers on `decisions`, `reviews`, `user_actions` + `blob_objects` BYTEA table for raw PDFs)

### For the Existing `vincara` Database (Currently at 23 Tables)
`vincara` already has `schema.sql` and `002`–`008`. Do **not** re-run `apply_schema.py` (it stops when tables already exist). Instead, through the Auth Proxy (`127.0.0.1:5433`), apply **only** `009_append_only_logs_and_blobs.sql` inside one transaction after asserting `current_database() = 'vincara'`, then verify `24` tables exist and `python scripts/db_health.py` prints `db: ok`, `vector: ok`, `chain: ok`.

### Durability After Restarts
After `008` and `009` are live, rules, lifecycle ledger (`scorings`, `gate2_signatures`, `shadow_evaluations`, `served_decisions`), issues (`issues`, `issues_chain`), rulebook (`rulebook_entries`, `rulebook_updates`), chained logs (`decisions`, `reviews`, `user_actions`), runs, events, audit events, users, sessions, policies, policy forms cache, embeddings, and raw PDFs (`blob_objects`: `runs/<id>/upload.pdf` and `policies/<sha>/policy.pdf`) all live in Cloud SQL.
- `reference.py` loads active policies directly from Postgres `policy_cache` even when `policy.pdf` is absent on disk.
- `GET /api/runs/{run_id}/document`, `page_image`, and workers materialize missing `upload.pdf` from `blob_objects`.
- `demo_users.db` is skipped when `ENV=production`.
- `STATE_BUCKET` remains enabled as an extra snapshot backup for local working files.

### Accounts Needed Before Full Gate 2 Demo
`vincara` currently has `admin`, `analyst`, and `approver`. Gate 2 sign-off requires three separate accounts (do not seed demo accounts in production):
- `compliance` role (signs the `compliance` leg)
- `risk` role (signs the `risk` leg)
- `it` role (signs the `it` leg)

## 4. Cutover Procedure (When Approved)

1. Confirm **no analysis is running** on the live site.
2. Confirm release prerequisites:
   - `kk` approves the 89 rules (if shipping them in the same cutover).
   - Decision made on `feat/cloud-sql` merge strategy (`main` currently has later commits beyond `8a5fe57`).
   - `test_split_deployment_cancel_handoff` regression from commit `b6cfd98` reviewed/fixed.
   - Missing `specimen_rbi_circular_consolidated.pdf` run executed if required for sign-off.
3. Record rollback anchors:
   - Live revision: `vincara-api-00008-qdf`
   - Secret version: `DATABASE_URL` version `1` (keep **enabled** until Neon is verified unused).
4. Through the Auth Proxy on `vincara`:
   - Apply `db/postgres/migrations/008_lifecycle_and_rulebook.sql` (verify 23 tables).
   - *(Only after kk's approval)* import `policy_rules.json` with `--approved-by "<NAME>"`.
   - Confirm `SELECT count(*) FROM policies WHERE status='active'` = 41, `SELECT count(*) FROM embeddings` = 1,442, and all 3 accounts exist (`admin@vincara.os`, `analyst@vincara.os`, `approver@vincara.os`).
5. Copy the 42 policy PDF folders under `policy_store/` into the `STATE_BUCKET` snapshot (or upload through Admin UI after switch) so Cloud Run workers can access raw PDF bytes alongside Postgres rows.
6. Add `DATABASE_URL` version `2` in Secret Manager (via stdin/file — never command-line echo):
   ```powershell
   # Build socket URL in a local script from vincara_app.txt; pipe into:
   gcloud secrets versions add DATABASE_URL --project=project-01a42d0a-7ae3-4bc7-95c --data-file=-
   ```
7. Merge the approved branch and deploy via `cloudbuild.yaml` (which attaches `--set-cloudsql-instances=vincara-db:asia-southeast1:vincara-db` and picks up `DATABASE_URL:latest` = version `2`).
8. Post-switch verification:
   - `GET /api/health` returns `{"ok": true}`
   - Sign in as `admin@vincara.os`, `analyst@vincara.os`, `approver@vincara.os`
   - Confirm `/api/runs` is empty on the fresh database and `/api/lifecycle/audit` verifies `rules`, `lifecycle`, and `issues` from Postgres without creating local `.db`/`.jsonl` files
   - Confirm policy list shows 41 active policies (1 withdrawn excluded)
   - Run one short circular end-to-end; open findings and audit chain; confirm `runs` row and `embeddings` count persist across a no-op revision restart
   - Confirm Neon network egress stops rising (can lag ~1 hour)
   - Confirm every teammate updates their local `.env` to the Cloud SQL Auth Proxy URL (never Neon).

## 5. Rollback to Previous Site (Neon)

If any post-switch check fails:

1. **Pin traffic back to the pre-switch Cloud Run revision immediately** (takes seconds, no rebuild):
   ```powershell
   gcloud run services update-traffic vincara-api `
     --project=project-01a42d0a-7ae3-4bc7-95c `
     --region=asia-southeast1 `
     --to-revisions=vincara-api-00008-qdf=100
   ```
   Revision `vincara-api-00008-qdf` has no `--set-cloudsql-instances` annotation and was deployed against `DATABASE_URL` version `1` (Neon).
2. **Prevent future builds from picking up version `2`:**
   ```powershell
   gcloud secrets versions disable 2 --secret=DATABASE_URL --project=project-01a42d0a-7ae3-4bc7-95c
   ```
   (Verify `gcloud secrets versions list DATABASE_URL --project=project-01a42d0a-7ae3-4bc7-95c` shows version `1` is `enabled`.)
3. **Verify rollback:**
   - `GET https://vincara-api-rm3caiqrqa-as.a.run.app/api/health` returns `{"ok": true}`
   - Existing pre-switch runs and policies on Neon are visible again
   - No Cloud Run logs show `DATABASE_URL` or Cloud SQL socket errors.
4. Keep Cloud SQL `vincara` intact while diagnosing; do not delete data.
