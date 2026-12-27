# Architecture Facts — VINCARA OS (Jatayu UC2)

This document records verified implementation facts, file-and-line citations, and observed runtime/test evidence from the repository. It is an evidence source for an architecture document, not the architecture document itself.

**Verification stance used throughout this file:**
- **Read**: inspected directly in repository source files, configuration, ADRs, or reports.
- **Ran**: executed directly in this environment and observed in command output.
- **Did not verify**: present in the repository but not executed or observed end-to-end here.

---

## 1. Identification

- **Project name**: Regulatory Circular to Live Rule Engine — VINCARA OS (`jatayu-uc2`, `pyproject.toml:1-4`, `web/src/scenes/SignIn.tsx`) [Read]
- **Team name**: Green Sync Innovators (`pyproject.toml:4`) [Read]
- **Repository / branch / commit**: `main` at `71234c1` (`git rev-parse --short HEAD`, `git branch --show-current`) [Ran]
- **Date of extraction**: 2026-12-27 [Ran]

### Problem summary
Banks receive regulatory circulars as PDFs (text-layered or scanned) and manually read each clause, compare obligations against internal bank policies and live lending rules, draft rule updates, and coordinate multi-team sign-offs. Errors or missed obligations create regulatory drift, while unverified rule changes risk breaking live lending decisions. This system automates document intake/OCR, dual-reader obligation extraction, deterministic grounding/numeric/applicability checks, adversarial debate, three-way comparison, and a gated rule lifecycle from draft through backtest, three-leg sign-off, shadow execution, staged rollout, and rollback (`src/orchestrator/pipeline.py`, `src/store/rules.py`, `src/rollout/service.py`) [Read].

### Users and the seven roles (`src/api/auth.py:31-38`, `web/src/auth/access.json`) [Read]

| Role | Rank (`ROLE_RANK`) | Primary responsibility |
|---|---|---|
| `viewer` | `0` | Read-only access to runs, rules, versions, and audit trails |
| `compliance` | `0` | Signs or rejects the `compliance` leg of Gate 2 |
| `risk` | `0` | Signs or rejects the `risk` leg of Gate 2 |
| `it` | `0` | Signs or rejects the `it` leg of Gate 2 |
| `analyst` | `1` | Uploads circulars, starts analyses, reviews pages/disputes, authors and backtests rule drafts |
| `approver` | `2` | Approves or rejects suggested changes (blocked by maker-checker on runs they started) |
| `admin` | `3` | Manages bank policies, rulebook updates, shadow starts, rollout stages, rollbacks, and issue actions |

---

## 2. Scope

### Capabilities that work in code
- PDF intake with text-layer extraction and cascading local OCR (`src/docintel/api.py`, `src/docintel/ocr/cascade.py`) [Read].
- Dual-reader obligation extraction (`A1`, `A2`) with deterministic grounding (`C1`), numeric verification (`C2`), coverage audit (`C3`), and applicability (`C4`) (`src/orchestrator/machine.py`, `src/checks/`) [Read].
- Adversarial debate (`A3`, `A4`, `A5`) on disputed or unverified obligations (`src/orchestrator/lanes.py`, `src/agents/a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`) [Read].
- Three-way structural comparison (`circular` vs `policy` vs `rule`, `C5`) and gap/change-intent generation (`A6`) (`src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`) [Read].
- Append-only SHA-256 hash-chained audit logging (`C6`, `src/audit/c6.py`) [Read].
- Rule lifecycle management: draft authoring, 45,000-row historical backtest + self-test + impact check, three-leg Gate 2 sign-off, shadow execution, staged rollout (`0 -> 5 -> 25 -> 50 -> 100%`), issue reporting/blocking, and rollback (`src/store/rules.py`, `src/backtest/`, `src/gate2/`, `src/shadow/`, `src/rollout/service.py`, `src/issues/`) [Read].
- Versioned bank policy store with SHA-256 content addressing, background clause parsing/indexing, SSE ingestion stream, clause/analysis detail view, and non-destructive withdrawal (`src/knowledge/policy_store.py`, `src/api/policies.py`, `web/src/components/BankPoliciesPanel.tsx`) [Read, Ran].
- HTTP API + server-rendered SPA + A2A JSON-RPC facade with 14 skills (`src/api/app.py`, `src/api/a2a.py`, `web/src/App.tsx`) [Read, Ran].

### What it does not do
- **No multi-node distributed worker queue**: jobs run as local child processes spawned by a single-process `Supervisor` thread (`src/api/jobs.py:185-315`) [Read].
- **No object storage client**: uploaded PDFs and rendered PNGs reside on local disk (`storage/api/`); object storage integration is deferred (`pyproject.toml:30`, `docs/adr/0007-postgres-storage-placement.md`) [Read].
- **No push notifications on handover**: analysts, approvers, Gate 2 signers, and admins discover waiting work by opening their screens (no email/webhook/push notifier in `src/`) [Read].
- **No cryptographic signatures on audit chains**: audit chains are SHA-256 hash-chained, not asymmetric-key signed (`src/audit/c6.py:29-40`) [Read].
- **No live core-banking lending UI**: lending decisions flow through the evaluation API (`src/rules/evaluate.py`, `docs/reports/UI_BUILD_REPORT.md:152`) [Read].

### Synthetic / demonstration data (`data/`, `src/mockbank/`) [Read]
- **Bank profile**: `data/demo/bank_profile.json` (configured default in `src/api/config.py:45`) [Read].
- **Active obligations**: `data/demo/active_obligations.json` (`src/api/config.py:46`) [Read].
- **Borrowers and cohorts**: `data/demo/users.json` (5 synthetic borrowers seeded into `demo_users.db` by `src/users/store.py:55`, cohort ladder in `src/rollout/cohorts.py:8-14`) [Read].
- **Decision history**: `data/history/decisions_12m.jsonl.gz` (45,000 rows, 15,000 applications, 3,915 distinct customers, seed `20260701`, documented in `data/history/MANIFEST.md:1-18`) [Read].
- **Starting rules**: `data/history/rule_repository.json` and `src/mockbank/history.py`, imported into `rules.sqlite3` by `src/mockbank/seed.py` with `gates_source: "not_run"` (`src/store/rules.py:482`) [Read].

### External dependencies (by alias / architectural role)
- **Cloud model providers** (`src/audit/alias.py:19-24`, `config/models.toml:5-25`):
  - `service-c` (primary cloud inference chain, 5 key slots)
  - `service-a` (secondary cloud inference chain, 4 key slots)
  - `service-b` (tertiary cloud inference chain, 1 key slot)
  - `local-service` (local inference/embedding endpoint, `config/settings.py`)
- **Runtime & storage roles** (`pyproject.toml:5-47`, `web/package.json`):
  - Relational database engine (cloud SQL + vector extension when `DATABASE_URL` is set; local embedded SQLite otherwise) (`src/db/stores/factory.py`)
  - Local PDF parser and image renderer (`src/docintel/`)
  - Local OCR engines (cascade primary + fallback; optional local nano-OCR weights `ocria-nano` not committed to repo, `README.md:11`)
  - Password hashing (`argon2`, `src/api/auth.py:43`)
  - HTTP API server and background process manager (`src/api/app.py`, `src/api/jobs.py`)
  - Single-page web client, client state cache, animation runtime, and browser test runner (`web/package.json`)

---

## 3. Terms

- **Six agents (`src/agents/`)**:
  - `A1` (`a1_extractor.py`): extracts structured obligations from circular clauses [Read].
  - `A2` (`a2_verifier.py`): blind second reader that independently extracts obligations for cross-checking (`src/orchestrator/machine.py`) [Read].
  - `A3` (`a3_advocate.py`): argues in favor of an obligation interpretation during dispute resolution [Read].
  - `A4` (`a4_challenger.py`): challenges `A3`'s interpretation during adversarial debate [Read].
  - `A5` (`a5_adjudicator.py`): issues final ruling (`applies` / `does_not_apply`) and confidence on debated obligations [Read].
  - `A6` (`a6_gap_analyst.py`): produces structured change intents from `C5` diff outputs [Read].
- **Six code checks (`src/checks/`)**:
  - `C1` (`c1_grounding.py`): deterministic substring/offset grounding of extracted quotes against source clause text [Read].
  - `C2` (`c2_double_read.py`): deterministic numeric/threshold cross-check between `A1` and `A2` [Read].
  - `C3` (`c3_comparator.py`, `c3_coverage.py`): clause coverage audit flagging missed or partially extracted clauses [Read].
  - `C4` (`c4_applicability.py`): deterministic predicate evaluation of obligation applicability against the bank profile [Read].
  - `C5` (`c5_diff.py`): three-way structural diff (`circular_vs_policy`, `circular_vs_rule`, `policy_vs_rule`) [Read].
  - `C6` (`src/audit/c6.py`): append-only SHA-256 hash-chained audit event log [Read].
- **Three comparisons (`src/checks/c5_diff.py`, `src/api/readmodels.py:627-631`)**: `circular_vs_policy`, `circular_vs_rule`, and `policy_vs_rule`, each recording status (`compared`, `not_compared_*`, `skipped`) rather than collapsing missing references into passes [Read].
- **Drift (`src/orchestrator/pipeline.py:446`, `src/checks/c5_diff.py`)**: one or more structural differences detected between compared forms (`has_drift`) [Read].
- **Gate 2 (`src/gate2/`)**: three-leg human sign-off (`compliance`, `risk`, `it`) required before a rule version can move from `shadow` to `live` (`src/api/lifecycle.py`, `web/src/scenes/SignGate2Page.tsx`) [Read].
- **Shadow (`src/shadow/`)**: executing a candidate rule version alongside the live rule on synthetic/live traffic without affecting customer decisions (`src/rollout/service.py`) [Read].
- **Staged rollout (`src/rollout/cohorts.py:8-15`, `src/rollout/service.py`)**: progressive customer exposure across `0 -> 5 -> 25 -> 50 -> 100%`, gated by Gate 2, shadow coverage, stage order, minimum stage dwell time, monitors, and absence of open critical issues [Read].
- **Three active lifecycle states + retirement (`src/store/rules.py:21`)**: `draft`, `shadow`, `live`, and `retired` (DB `CHECK (status IN ('draft','shadow','live','retired'))`) [Read].
- **Maker-checker (`src/api/readmodels.py:733-738`)**: the user who started a check (`created_by`) cannot approve or reject its suggested changes (`403` enforced in API) [Read].
- **Separation of duties (`src/api/auth.py:31-38`, `src/gate2/`)**: Gate 2 requires three distinct accounts holding `compliance`, `risk`, and `it` roles; one account cannot sign two legs (`409`) [Read].
- **Hash-chained audit (`src/audit/c6.py:29-40`, `src/store/rules.py:66-76`)**: every event stores `prev_event_hash` and `SHA-256(canonical_json(prev_hash + body))` starting from `"GENESIS"`, protected by SQL `BEFORE UPDATE` and `BEFORE DELETE` triggers [Read].

---

## 4. Architectural Goals, Against the Real Code

- **Reusability**: `src/docintel/`, `src/checks/`, `src/audit/c6.py`, `src/store/rules.py`, and `src/knowledge/policy_store.py` are modular Python packages with explicit Pydantic contracts (`src/contracts/`) [Read]. UI primitives (`web/src/ui/kit.tsx`, `home.tsx`) are shared across scenes; `RoleDashboard.tsx` and `AdminPage.tsx` share card/panel patterns adapted from Corbel [Read].
- **Scalability**:
  - Within a run: `MAX_READERS = 4` concurrent reader calls (`src/orchestrator/machine.py:37,168,204`), `max_workers=2` for `L3` debate (`src/orchestrator/machine.py:487`), and `MAX_LANES = 4` concurrent obligation dispute lanes (`src/orchestrator/lanes.py:20`) [Read].
  - Across runs: `ApiSettings.concurrency` defaults to `1` worker process (`src/api/config.py:32`, `src/api/jobs.py:252`) [Read].
  - **Not tested at volume**: multi-worker concurrent runs (`concurrency > 1`) and large-scale Postgres load have not been benchmarked in this build [Did not verify].
- **Customizability**: without touching code, operators configure `config/models.toml` (6-slot provider/model chains and timeouts), `.env` (`DATABASE_URL`, API keys, `LLM_CACHE`, `API_SECURE_COOKIES`, `ROLLOUT_MIN_STAGE_SECONDS`, `API_REFERENCE_PROFILE`), stored policies via `/admin/policies`, and live rules via `RuleStore` (`src/api/config.py`, `config/models.toml`) [Read].
- **Extendibility**: adding a 7th agent requires adding a slot in `config/models.toml`, a subclass/client in `src/agents/`, and wiring it into `src/orchestrator/machine.py` or `lanes.py` [Read]. Adding a 4th comparison requires extending `DiffReport` (`src/contracts/`) and `diff_forms` (`src/checks/c5_diff.py`) plus `readmodels.comparisons` (`src/api/readmodels.py:621`) [Read].
- **Use of existing business logic**: `src/mockbank/seed.py` imports baseline rules (`RULE-MSE-COLLATERAL-01@7`, `RULE-MSE-PREPAY-01@3`, `RULE-MSE-TAT-01@2`) into `rules.sqlite3` with `gates_source: "not_run"` (`src/store/rules.py:482`) so nobody mistakes pre-existing synthetic bank rules for rules verified by this pipeline's backtest and Gate 2 [Read, Ran].
- **Time to market**: object storage (`boto3`) was omitted (`pyproject.toml:30`); container deployment is unverified; lending decisions have no UI; and `RuleStore`, `lifecycle`, `issues`, `rulebook`, and `demo_users` remain on local SQLite rather than Postgres (`src/db/stores/factory.py`) [Read].
- **Portability**: requires Python `>=3.11,<3.12` (`pyproject.toml:5`). Observed running on Windows 11 in `.venv` [Ran]; CI workflows and `docker/` (`api.Dockerfile`, `web.Dockerfile`, `docker-compose.yml`) target Linux containers [Read], **did not verify** Docker build/run.
- **Availability**:
  - Provider failure/timeout: `src/agents/client.py` rotates across the 8-entry fallback chain in `config/models.toml` (`service-c` -> `service-a` -> `service-b`). If all entries fail or offline mode hits a cache miss, `worker.py:72-83` maps the exception to a plain-language failure state (`"The AI service could not be reached..."`) [Read].
  - Embedder unreachable: `ApiSettings.policy_mode = "auto"` (`src/api/config.py:48`) skips policy comparison with a visible `not_compared` reason instead of silently passing; `"required"` fails the run [Read].
  - Database unreachable: `connect_postgres_with_retry` (`src/db/stores/pg_backend.py`) retries transient connection drops; unrecovered failure returns HTTP 500 (`src/api/app.py:227`) [Read].
- **Performance** (measured in `docs/reports/UI_BUILD_REPORT.md:19-44`, `scripts/time_run.py` on the amendment circular, live rules, no cache) [Read]:
  - Sequential baseline: `350.7 s` (Run 1: `109.5 s` reading, `238.9 s` disputes) and `145.9 s` (Run 2: `36.6 s` reading, `104.1 s` disputes).
  - With parallel dispute lanes (`src/orchestrator/lanes.py`): `92.3 s` / `98.3 s` (`3.1x–3.4x` model-time overlap).
  - With parallel readers + parallel dispute lanes (`src/orchestrator/machine.py` + `lanes.py`): `227.0 s` / `85.9 s` (`2.7x–3.0x` overlap).
  - Unknown policy parsing/indexing added ~`54 s` on a 2-page specimen; cached policies skip this (`docs/reports/UI_BUILD_REPORT.md:43`) [Read].

---

## 5. Reusable Components and Third-Party Pieces

- **Self-contained reusable modules**:
  - `src/docintel/`: PDF text/layout extraction + cascading OCR (`CascadeResult` contract, `ADR 0001`).
  - `src/audit/c6.py` & `src/audit/alias.py`: generic hash-chained append-only audit log + identifier aliaser.
  - `src/store/rules.py`: trigger-protected append-only versioned rule store with partial unique `live` index.
  - `src/knowledge/policy_store.py`: content-addressed (SHA-256) document store with parse caching and non-destructive withdrawal.
- **Third-party architectural dependencies**: ASGI web framework, typed settings/validation, relational DB drivers (SQLite + Postgres/vector), local PDF/OCR/image processing, argon2 password hashing, SPA UI/routing/query-cache/animation libraries [Read].

---

## 6. The Architecture Itself

### Overview
A circular PDF enters via `/api/uploads` -> `/api/runs`, is parsed by `docintel` (text layer + OCR cascade), read independently by `A1`/`A2`, checked deterministically by `C1–C4`, debated by `A3–A5` where disputed, compared against active policy and live rules by `C5`, and summarized into change intents by `A6`, with every step written to the `C6` hash-chained audit log. Approved changes become rule drafts (`RuleStore`), pass backtest (`45,000` rows), receive 3-leg Gate 2 sign-off, run in shadow, and roll out in stages (`0 -> 5 -> 25 -> 50 -> 100%`) or roll back on critical issues [Read].
*Diagram*: Left-to-right pipeline box flow: `[PDF Intake & OCR]` -> `[A1/A2 Dual Read + C1-C4 Checks]` -> `[A3-A5 Debate Lanes]` -> `[C5 3-Way Diff + A6 Intents]` -> `[Approver -> Draft -> Backtest -> Gate 2 -> Shadow -> Staged Rollout]`, with a bottom bus `[C6 Hash-Chained Audit Log]` receiving arrows from every stage [Read].

### Logical view (module responsibilities)
- `src/api`: HTTP endpoints, auth/CSRF, job queue/supervisor, read models, SSE streams, A2A JSON-RPC facade.
- `src/agents`: `A1–A6` agent prompts, schemas, and `AgentClient` fallback/aliasing (`client.py`).
- `src/checks`: deterministic `C1–C5` verifiers.
- `src/orchestrator`: state machine (`machine.py`), parallel dispute lanes (`lanes.py`), end-to-end pipeline (`pipeline.py`).
- `src/docintel`: PDF layout, segmentation (`segment.py`), and OCR cascade (`ocr/cascade.py`).
- `src/knowledge`: `PolicyStore` (`policy_store.py`), hybrid index (`index.py`), embedder (`embed.py`).
- `src/store`: `RuleStore` (`rules.py`) SQLite persistence.
- `src/backtest`, `src/impact`, `src/gate2`, `src/shadow`, `src/rollout`, `src/issues`: rule lifecycle engines.
- `src/audit`: `C6` hash-chained audit log (`c6.py`) and aliasing (`alias.py`).
- `src/db`: `StoreBundle` factory (`stores/factory.py`), Postgres (`pg_backend.py`) and file (`file_backend.py`) backends.
- `web/`: SPA client (`App.tsx`, `shell/Shell.tsx`, `scenes/`, `components/`, `auth/access.json`).
*Diagram*: Layered boxes: Top `[web/ SPA]` -> `[src/api HTTP & A2A]` -> `[src/orchestrator + src/agents + src/checks]` & `[Lifecycle: backtest, gate2, shadow, rollout, issues]` -> Bottom `[src/db StoreBundle + src/store + src/knowledge + src/audit]`.

### Use case view (end-to-end path)
1. **Analyst** uploads circular + selects policy (`/new` -> `POST /api/runs`).
2. **Worker** runs `docintel`, `A1–A6`, `C1–C6` and writes run artifact + audit chain.
3. **Approver** (different person from Analyst) approves/rejects suggested changes (`POST /api/runs/{id}/changes/{cid}/decision`).
4. **Analyst** authors rule draft (`POST /api/runs/{id}/changes/{cid}/draft`) and runs backtest (`POST /api/backtest/{rule_id}/{version}`).
5. **Compliance**, **Risk**, **IT** (three distinct accounts) each sign their Gate 2 leg (`POST /api/gate2/{rule_id}/{version}/sign`).
6. **Admin** starts shadow (`POST /api/shadow/{rule_id}/{version}/start`) and advances rollout stages (`PATCH /api/rollout/{rule_id}/stage`).
7. Any **Analyst/Approver/Admin** can report a critical issue (`POST /api/issues`), which blocks rollout advancement and arms **Admin** rollback (`POST /api/rollout/{rule_id}/rollback`).
*Diagram*: Swimlane sequence with actors (`Analyst`, `Worker`, `Approver`, `Compliance/Risk/IT`, `Admin`) and arrows carrying the HTTP/CLI calls above.

### Implementation view
- Python package `src/` + `config/` (`models.toml`, `settings.py`) + `data/` (`demo/`, `history/`) + `db/postgres/schema.sql` + `web/src/` (built into `web/dist/` and served by `src/api/app.py:794-805`) [Read].
*Diagram*: Package dependency tree showing `web/` -> `src/api` -> `{src/orchestrator, src/rollout, src/gate2, src/backtest, src/shadow, src/issues}` -> `{src/contracts, src/db, src/store, src/knowledge, src/audit}`.

### Process view
- **API process** (`python -m src.api.app`): runs ASGI server, serves `web/dist`, handles HTTP/SSE/A2A, and runs `Supervisor` daemon thread (`src/api/jobs.py:185`, `0.5 s` tick loop) [Read].
- **Worker process** (`python -m src.api.worker <run_dir>`): spawned via `subprocess.Popen` per queued run up to `ApiSettings.concurrency` (`1` by default, `src/api/config.py:32`); writes `heartbeat` every `2.0 s` (`src/api/worker.py:61`) and `result.json` on exit; executes `A1/A2` (`MAX_READERS=4`) and `A3–A6` (`MAX_LANES=4`) concurrently via thread pools [Read].
*Diagram*: Two OS process boxes (`API + Supervisor Thread` and `Worker Child Process`) connected by `subprocess.Popen` spawn, `heartbeat` / `result.json` files, and Postgres/SQLite shared stores; inside `Worker`, fan-out arrows to 4 reader threads and 4 dispute lane threads.

### Deployment view
- **Running today**: single local API+Supervisor process serving `web/dist` on `127.0.0.1:8000`, spawning local worker child processes, connected to cloud Postgres (`DATABASE_URL` in `.env`) for `StoreBundle` and local disk (`storage/api/`) for remaining stores and files [Ran].
- **Not deployed**: `docker-compose.yml` (`api`, `worker`, `web` containers) has never been built or run in this environment [Did not verify].
*Diagram*: Host node (`127.0.0.1:8000` API+Supervisor + Worker subprocesses + `storage/api/*.sqlite3/*.db` + `storage/llm_cache`) with outbound HTTPS arrows to Cloud Postgres (`DATABASE_URL`) and Cloud Model Services (`service-c`, `service-a`, `service-b`).

---

## 7. Core Technical Services

### Persistence (`src/db/stores/factory.py:45-70`) [Read, Ran]
`get_stores()` selects Postgres vs file backend from `DATABASE_URL`. `StoreBundle` covers **five** stores only; four stores + borrower store remain on local disk:

| Store | Backend when `DATABASE_URL` is Postgres | Location / Table |
|---|---|---|
| `runs` | **Postgres** (`PgRunStore`) | `runs`, `events` tables |
| `audit` | **Postgres** (`PgAuditStore`) | `audit_events` table |
| `auth` | **Postgres** (`PgAuthStore`) | `users` table (sessions in `sessions` table) |
| `embeddings` | **Postgres** (`PgEmbeddingStore`) | `embeddings` table |
| `policies` | **Postgres** (`PgPolicyStore`) | `policies`, `policy_cache` tables |
| `rules` | **Local disk (SQLite)** (`src/store/rules.py`) | `storage/api/rules.sqlite3` (`rule_versions`, `rule_audit`) |
| `lifecycle` | **Local disk (SQLite)** (`src/api/lifecycle.py`) | `storage/api/lifecycle.db` |
| `issues` | **Local disk (SQLite + JSONL)** (`src/issues/`) | `storage/api/issues.db`, `issues_chain.jsonl` |
| `rulebook` | **Local disk (SQLite)** (`src/rulebook/`) | `storage/api/rulebook.db` |
| `demo_users` | **Local disk (SQLite)** (`src/users/store.py`) | `storage/api/demo_users.db` |

- **Append-only & one-live guarantees (`src/store/rules.py:48-61`)**: `rule_versions_no_update` and `rule_versions_no_delete` triggers abort mutations to immutable columns/rows; `rule_versions_one_live` unique partial index `ON rule_versions(rule_id) WHERE status = 'live'` enforces at most one live version per rule [Read].

### Inter-process communication
- **API <-> Worker**: `Supervisor` spawns `python -m src.api.worker <run_dir>`, communicates via `job` store, `heartbeat`, `cancel.request`, `result.json`, and tails audit events into normalized SSE stream (`GET /api/runs/{id}/events`, `src/api/jobs.py:1-5,260-360`) [Read].
- **Policy ingestion SSE**: `GET /api/admin/policies/{sha256}/events` streams `queued`, `preprocess`, `ocr`, `index`, `done`/`error` (`src/api/policies.py:249-275`) [Read].
- **A2A JSON-RPC (`src/api/a2a.py:77-250`)**: exposes 14 skills (`document_ingest_ocr`, `obligation_extraction`, `blind_verification_and_grounding`, `adversarial_debate`, `policy_and_rule_comparison`, `gap_analysis_and_change_intents`, `audit_chain_verification`, `page_inspection`, `rule_registry_and_drafts`, `rule_lifecycle_rollout`, `bank_policy_store`, `rulebook_monitoring`, `compliance_issues`, `role_overview_and_metrics`) [Read].

### Authentication and authorization (`src/api/auth.py:30-115`) [Read]
- **Human sessions**: Argon2id password hashes (`PasswordHasher`), server-side sessions (`cc_session` HttpOnly cookie) + CSRF double-submit header (`x-csrf-token` matching `cc_csrf` cookie). Login rate-limited (`10/min` default, `src/api/config.py:40`) [Read].
- **Agent bearer**: optional `A2A_BEARER_TOKEN` with expiry and bound role (`A2A_BEARER_ROLE`, default `analyst`, `src/api/a2a.py:268-280`) [Read].
- **Role hierarchy & Gate 2 exception**: `User.can(need)` grants `admin` all rank permissions (`ROLE_RANK`), **except** Gate 2 legs (`compliance`, `risk`, `it`) which require exact role match (`src/api/lifecycle.py`, `src/gate2/`), so `admin` rank cannot sign a Gate 2 leg (`403` verified in `tests/test_api/test_access_mirror.py`) [Read, Ran].

### Error handling
- **Non-raising OCR cascade**: `OcrCascade.run()` returns `CascadeResult(gate_passed, gate_result, trace)` preserving exact failure reasons (`docs/adr/0001-ocr-cascade-non-raising-result.md`) [Read].
- **Failed vs empty comparisons**: missing policy/rule sets `not_compared_missing_*` (never `aligned`), surfaced in `readmodels.comparisons` and UI (`src/api/readmodels.py:621-656`, `web/tests/designSystem.test.tsx`) [Read, Ran].
- **Request validation (`422`)**: `src/api/app.py:213-227` logs `exc.errors()` at `WARNING` level with method/path while returning `{"code": "invalid", "message": "Some of the information sent was not valid."}` [Read, Ran].

### Logging & audit (`src/audit/c6.py`, `src/audit/alias.py`) [Read]
- `AuditLog.append` canonicalizes event JSON, computes `SHA-256(prev_hash + body)`, and inserts with trigger-enforced immutability.
- `alias_names` (`src/audit/alias.py`) replaces provider/model/host identifiers with `service-a` / `service-b` / `service-c` / `local-service` before artifact persistence.
- **What the chain proves / does not prove**: proves sequential integrity and tamper detection within the database (`verify()`), **does not** prove external non-repudiation (no asymmetric key signature) [Read].

### Transaction management
- `RuleStore` wraps rule status transitions + `rule_audit` hash-chain inserts inside a single SQLite transaction (`src/store/rules.py`) [Read].
- Mid-run worker crash: `Supervisor._pump` detects dead PID without `result.json` (`src/api/jobs.py:332-360`) and marks the run `failed`; partial audit events already flushed remain in `audit_events` [Read].

---

## 8. Risks and Limitations

1. **Reader independence & unmeasured recall**: `ADR-0005` was superseded (`docs/adr/0005-keep-same-family-primary-disclosed.md:62-82`) when cloud chains assigned distinct families (`a1`/`a2` and `a3`/`a4`), **but recall has not been re-measured** on `rbi_msme_amendment_2026.pdf` or the held-out set for this configuration [Read, Did not verify].
2. **Held-out accuracy is not independent**: held-out fixtures share authoring/prompting lineage with the team's own development corpus [Read].
3. **No handover notifications**: no email/webhook/push alerts when a run finishes, a change awaits approval, or Gate 2 awaits signatures [Read].
4. **Audit chain is hashed, not signed**: SHA-256 chaining detects tampering if the chain is verified, but lacks cryptographic signatures (`src/audit/c6.py`) [Read].
5. **Reference profile & active obligations are demonstration data**: `data/demo/bank_profile.json` and `active_obligations.json` have no DB store (`src/api/config.py:45-46`) [Read].
6. **Incomplete Postgres migration**: `rules`, `lifecycle`, `issues`, `rulebook`, and `demo_users` remain on local SQLite (`src/db/stores/factory.py`) [Read].
7. **Docker never built**: `docker-compose.yml` and `docker/*.Dockerfile` are untested [Did not verify].
8. **Environmental test failures**: tests requiring live local embedding servers (`pyproject.toml:59`) or uncommitted `ocria-nano@1.5.0` weights fail or skip in environments without those local services/weights (`pyproject.toml:59-64`), and are not code defects [Read].
9. **First-difference gap narration**: `A6` surfaces `diffs[0]` as the suggested change summary (`docs/reports/UI_BUILD_REPORT.md:146-148`) [Read].

---

## 9. Alternatives Considered (`docs/adr/`) [Read]

| ADR | Decided | Rejected | Why & Cost |
|---|---|---|---|
| **0001** (`0001-ocr-cascade-non-raising-result.md`) | `OcrCascade.run()` returns non-raising `CascadeResult` | Raising `OcrEscalation` | Preserves per-engine failure detail; cost: updated 2 older tests |
| **0002** (`0002-promotion-only-through-rollout.md`) | Shadow -> live only via `/api/rollout/{id}/stage` | Promoting via `/rules/.../status` | Prevents bypassing issue/stage/dwell gates; cost: `409 use_rollout` on status route |
| **0003** (`0003-gates-verified-at-api-boundary.md`) | Verify promotion gates in `src/api/rules.py`; `RuleStore` is persistence | Importing gate engines into `RuleStore` | Avoids circular imports and preserves isolated store tests; cost: direct Python callers can pass `gates_passed` |
| **0004** (`0004-stages-10-12-api-demo-narration.md`) | Keep stages 10–12 API-only initially (later UI screens added in `feat/full-ui`) | Building 3 complex screens pre-demo | Avoided untested UI churn before initial review |
| **0005** (`0005-keep-same-family-primary-disclosed.md`) | **Superseded** 2026-12-27: initially kept same-family chains; now distinct cloud families | Cross-family trial that missed PMEGP/KVIC on clause `a` | Recall on current cross-family cloud chains remains unmeasured |
| **0006** (`0006-policy-store-withdraw-never-delete.md`) | Mark policies `withdrawn`; refuse delete (`409`) if referenced | Hard-deleting PDFs/rows | Preserves historical comparison provenance; cost: disk/DB retention |
| **0007** (`0007-postgres-storage-placement.md`) | Split placement: metadata/JSONB in Postgres, binaries in object storage, caches on volume | Storing PDFs/PNGs/caches in Postgres | Prevents DB bloat and backup contention; cost: `boto3` deferred |

---

## 10. Appendix Material

### Expected response times (`docs/reports/UI_BUILD_REPORT.md:21-44`) [Read]
- Amendment circular (no cache, real cloud AI): `85.9 s – 227.0 s` total (`23.9 s – 51.0 s` reading, `59.7 s – 172.3 s` disputes) with parallel readers and up to 4 dispute lanes.
- Unknown 2-page policy parse + index: `~54 s`; cached policies skip this step.

### Critical components (failure impact)
- `src/db/stores/factory.py` + `DATABASE_URL` Postgres: breaks login, run tracking, audit writes, and policy lookups.
- `src/store/rules.py` (`rules.sqlite3`): breaks rule comparisons (`no_rules`) and lifecycle transitions.
- `src/agents/client.py` + `config/models.toml`: breaks new circular extraction/debate when all 3 cloud chains are unreachable.
- `src/api/jobs.py` (`Supervisor`): stops queued runs from starting or streaming SSE events.

### Tested and verified
- **Python API suite**: `pytest tests/test_api` -> **202 passed** [Ran].
- **End-to-end HTTP lifecycle**: `pytest tests/test_e2e/test_lifecycle_over_http.py` -> **15 passed** [Ran].
- **Web unit suite**: `npm test` -> **22 test files, 138 tests passed** [Ran].
- **Browser verification**: all 7 real `@gmail.com` accounts signed in, landed on role homes and role dashboards, `/admin/policies` uploaded `specimen_policy.pdf` (`2 pages, 8 clauses`) and `scanned_sample.pdf` (`1 page, 9 clauses` via OCR), and all 6 non-admin roles received `403` on `POST /api/admin/policies` [Ran].
- **Typecheck & build**: `npm run typecheck` (`0` errors) and `npm run build` (exit `0`) [Ran].

### What has never been tested
- Full `pytest` run in this environment stalled at 46% after ~5 minutes with earlier failures outside `tests/test_api` [Did not verify].
- Browser E2E suite (`e2e/*.spec.ts`) was not updated or executed after the shell/navigation move from top header to `SideNav` [Did not verify].
- `docker-compose.yml` multi-container build and deployment [Did not verify].
- Cross-family recall on `rbi_msme_amendment_2026.pdf` after `ADR-0005` supersession [Did not verify].
- Multi-worker concurrent load (`API_CONCURRENCY > 1`, `WEB_CONCURRENCY > 1`) [Did not verify].
