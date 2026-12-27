# VINCARA OS — Google Cloud Run Deployment Report

**Date:** 2026-12-27  
**Branch:** `deploy/cloud-run` (based on `main` @ `9fe8425`)  
**Live URL:** https://vincara-api-rm3caiqrqa-as.a.run.app  
**Active Revision:** `vincara-api-00001-xm6` (100% traffic)

---

## 1. Google Cloud Resources (no secret values)

| Resource | Value |
|---|---|
| Project ID | `project-01a42d0a-7ae3-4bc7-95c` (`VINCARA OS`, number `908033598387`) |
| Region | `asia-southeast1` (matches Neon Postgres `ap-southeast-1`) |
| Artifact Registry | `asia-southeast1-docker.pkg.dev/project-01a42d0a-7ae3-4bc7-95c/vincara` |
| Cloud Run Service | `vincara-api` (`4Gi` RAM, `2` vCPU, `gen2`, `--no-cpu-throttling`, `min=1`, `max=1`, `concurrency=80`, `timeout=3600`) |
| State Bucket | `gs://project-01a42d0a-7ae3-4bc7-95c-vincara-state` (uniform bucket-level access, public access prevention enforced) |
| Runtime Service Account | `vincara-run@project-01a42d0a-7ae3-4bc7-95c.iam.gserviceaccount.com` (`roles/storage.objectUser` on bucket + `roles/secretmanager.secretAccessor` per secret) |
| Build Service Account | `vincara-build@project-01a42d0a-7ae3-4bc7-95c.iam.gserviceaccount.com` (`roles/run.admin`, `roles/artifactregistry.writer`, `roles/logging.logWriter` on project; `roles/iam.serviceAccountUser` on `vincara-run`) |
| Cloud Build Trigger | `vincara-api-main` (`locations/global/triggers/93a3e2b4-f5b0-4ccd-a490-9fbab0845ecb`), 1st-gen GitHub (`vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`), branch `^main$`, ignores `docs/**` |
| First Build ID | `2261a23c-2493-4a9e-8c98-a8f82efd9023` — **`SUCCESS`** (`8m48s`) |

### Secrets in Secret Manager (names only — all 13 bound per secret)
- `A2A_BEARER_TOKEN`
- `API_SESSION_SECRET`
- `BEDROCK_API_KEY_1` to `BEDROCK_API_KEY_5`
- `DATABASE_URL` (Neon pooled URL, `ap-southeast-1`, `sslmode=require`)
- `NVIDIA_API_KEY`
- `TYPHOON_API_KEY_1` to `TYPHOON_API_KEY_4`

---

## 2. Files Changed on `deploy/cloud-run`

| Commit | Files | Purpose |
|---|---|---|
| `35229ec` | `src/api/app.py`, `tests/test_api/test_app_hosting.py` | **3a**: Honor `PORT` env var before `API_PORT` and `8000` |
| `03695a9` | `src/api/app.py`, `tests/test_api/test_app_hosting.py` | **3b**: `timeout_graceful_shutdown=3` on `uvicorn.run` |
| `0869b3a` | `src/api/reference.py`, `tests/test_api/test_reference_cloud_embed_gate.py`, `tests/test_api/test_reference_pg_missing_pdf.py` | **3c**: Remove dead `reference_policy_pdf` blocks |
| `6aa6f47` | `src/db/stores/{protocols,file_backend,pg_backend}.py`, `src/api/jobs.py`, `tests/test_api/test_supervisor_traffic.py` | **3d**: `list_non_terminal_jobs()` queried once per tick, `2.0s` idle / `0.5s` busy |
| `461e0e4` | `src/db/connection.py` | **3e**: Add `check=ConnectionPool.check_connection` |
| `be50bea` | `src/api/auth.py` | **3f**: Load `user_names()` from Postgres store with 60s cache |
| `ed93fea` | `src/db/stores/{protocols,file_backend,pg_backend}.py`, `src/api/users.py`, `tests/test_api/test_users_set_password.py` | **3g**: `python -m src.api.users set-password EMAIL --password-stdin` (verified live on Neon; revoked 10 + 13 old sessions) |
| `2c2d4d0` | `scripts/storage_sync.py`, `docker/start.py`, `tests/test_storage_sync.py` | **4**: GCS tar.gz snapshot sync (SQLite `backup()`, 30s loop, `LATEST` generation precondition, keep newest 50 + `LATEST`, SIGTERM flush) |
| `1d5e3a4` | `.dockerignore`, `docker/requirements.in`, `docker/requirements.lock`, `docker/api.Dockerfile` | **5**: Pinned CPU-only Linux x86_64 lock (`torch==2.16.0+cpu`, no CUDA/paddle/streamlit/sentence-transformers), non-root `app` user, `docker/start.py` entrypoint |
| `69b5d69` / `40964fb` | `scripts/gcp_push_secrets.py`, `cloudbuild.yaml` | **6.5 & 8**: Secret push helper + Cloud Build pipeline matching all 13 secrets |

---

## 3. Section 11 Verification Results

| Check | Status | Evidence |
|---|---|---|
| `GET /api/health` | **PASS** | `200` — `{"ok":true,"storage_writable":true,"worker_supervisor_alive":true,"queued":0,"running":0}` |
| `GET /` (SPA) | **PASS** | `200` |
| Wrong password refused | **PASS** | `POST /api/auth/login` → `401` |
| Unauthenticated `/api/reference` | **PASS** | `401` |
| Account password rotation (**3g**) | **PASS (live on Neon)** | All 7 accounts updated with unique `secrets.token_urlsafe(16)` passwords; revoked 10 sessions (`vijay.admin@gmail.com`) and 13 sessions (`susai@gmail.com`) |
| State bucket snapshot | **PASS** | `LATEST` and `snapshots/20261227T131139Z-vincara-api-00001-xm6.tar.gz` created automatically after startup |
| Cloud Run ERROR logs (last 30m) | **PASS** | `0` errors |
| `ocria-nano` build check | **NOTE (expected fallback)** | `OcriaAvailability(available=False, reason='... missing: runtime/onnxruntime.dll')` — falls back cleanly to RapidOCR (`OCRIA_NANO_SHA256` lists a Windows DLL) |
| Neon schema & migrations (`002`–`006`) | **PASS** | `pgvector 0.8.7`, 17 tables present, `embeddings.embedding` is `vector(1024)`, `policy_cache` present, `rule_versions.finding_id` present, `rule_audit` chain `ok` |
| Full Python test suite vs `9fe8425` | **PASS (0 new failures)** | Branch: `862 passed, 36 failed, 43 skipped` vs Base: `852 passed, 35 failed, 43 skipped` (+10 new passing). The 1 checkout-only mismatch (`test_held_out_reproducibility.py`, CRLF) passed after restoring files (`1 passed in 13.35s`) |
| Local Postgres test coverage note | **OPEN (by design)** | All local pytest runs used SQLite, so Postgres paths of **3c**, **3d**, and **3f** are proven only against the deployed service |
| Authenticated UI sign-in, `/api/reference` 200, 2–3 page circular analysis (**11.5**), live AI provider pings (**11.6**), restart persistence test (**11.7**), 10-min idle Neon transfer check (**11.9**) | **POSTPONED (unproven)** | Hosting persistence & end-to-end analysis are unproven until **11.5** and **11.7** are run against Neon after the teammate finishes DB work |

---

## 4. Operations Guide

### Automatic deploys
- Pushing or merging to `main` **by any contributor** automatically triggers Cloud Build trigger `vincara-api-main` (1st-gen GitHub connection, enabled, watches `main$`, no author filter, ignores changes only in `docs/**`). It builds `docker/api.Dockerfile`, pushes a `$COMMIT_SHA`-tagged image, and deploys to Cloud Run with no manual step.
- Watch the latest build log:
  ```powershell
  $id = gcloud builds list --project=project-01a42d0a-7ae3-4bc7-95c --limit=1 --format="value(id)"
  gcloud beta builds log $id --project=project-01a42d0a-7ae3-4bc7-95c --stream
  ```
- Temporarily disable automatic deploys:
  ```powershell
  gcloud builds triggers update github vincara-api-main --project=project-01a42d0a-7ae3-4bc7-95c --disabled
  ```
  *(Or toggle it off in Cloud Console → Cloud Build → Triggers.)*
- **Warning:** Do not merge to `main` while an analysis is running — a deploy restarts the container and fails that in-progress analysis.

### Roll back to a previous revision
```powershell
gcloud run services update-traffic vincara-api --region=asia-southeast1 --to-revisions=<OLD_REVISION>=100
```

### Rotate / change a secret
1. Add a new version in Secret Manager (`gcloud secrets versions add <NAME> --data-file=-`).
2. Deploy a new revision so Cloud Run reads `:latest`:
   ```powershell
   gcloud run services update vincara-api --region=asia-southeast1 --update-env-vars=SECRET_REFRESH=$(Get-Date -UFormat %s)
   ```

### Turn off to save money
```powershell
gcloud run services update vincara-api --region=asia-southeast1 --min-instances=0
```

### Important deploy warning
- **Do not merge to `main` while an analysis is running** — a deploy restarts the container and stops that in-progress run.

---

## 5. Known Limits & Cost Estimate

- **Snapshot persistence limit (Section 4):** Local SQLite/JSONL/PDF files under `API_DATA_DIR` are snapshotted every `30s` and on `SIGTERM`. A hard crash can lose up to ~30 seconds of local file writes, and writes made during a revision takeover can be lost. Full fix (moving rule, issue, rulebook, and lifecycle stores to Neon) is deferred.
- **Neon compute hours:** With `--min-instances=1` and the background supervisor running continuously, check your Neon plan's monthly compute-hour limit (~400 hrs at smallest compute size on free tier ≈ 16 days before suspension until next month).
- **Estimated Cloud Run cost (`asia-southeast1`, `min-instances=1`, `2 vCPU`, `4 GiB`, always-allocated CPU):** Check the current [Google Cloud Run pricing page](https://cloud.google.com/run/pricing) for exact Tier 2 (`asia-southeast1`) rates; always-on `2 vCPU / 4 GiB` is billed continuously per vCPU-second and GiB-second (typically ~$90–$140 USD/month without committed-use discounts), plus negligible Artifact Registry/GCS/Cloud Logging usage.
