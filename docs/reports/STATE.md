# Project State — Handover Note

**Commit:** `0038b99` (`main`, pushed to `origin/main`)  
**Date:** 2026-12-27  

## 1. What Runs on This Commit
- Regulatory circular intake (PDF upload or public `https://` PDF URL) through page routing, optical reading where needed, clause segmentation, obligation extraction, independent second-reader verification, deterministic quote grounding, deterministic number double-read, applicability checks, adversarial debate, three-way comparison, Change Intents, human decisions, rule draft creation, backtesting, three-leg Gate 2 signatures, shadow evaluation, staged rollout, issue reporting with manual rollback, and an append-only hash-chained audit trail.
- Dual-mode access: browser web application using session cookies and CSRF tokens for people, plus a single-agent A2A interface (`/.well-known/agent-card.json` and `POST /a2a`) for automated callers.
- All nine superseded remote branches (`docs/final-project-report`, `design/redesign-foundations`, `ingestion/liteparse`, `ingestion/gate-b0`, `perf/fetch`, `chore/redact-provider-names`, `feat/blind-read-and-deployment-status`, `fix/persist-llm-records`, `setup/akash-s`) have been deleted from `origin`.

## 2. The Seven Roles and What Each Can Do
| Role | Primary Capabilities |
| --- | --- |
| `viewer` | Read-only access to runs, comparisons, obligations, and audit records. |
| `analyst` | Upload circulars (or submit public URLs), start/cancel checks, draft rule versions from approved changes, run backtests, and report issues. |
| `approver` | Review and approve/reject suggested changes (maker-checker enforced: cannot approve own run). |
| `compliance` | Sign the `compliance` leg of Gate 2 and move approved drafts into shadow evaluation. |
| `risk` | Sign the `risk` leg of Gate 2. |
| `it` | Sign the `it` leg of Gate 2. |
| `admin` | Manage bank policies, rulebook updates, rollout stages, issue actions (`acknowledge`, `hold`, `resolve`, `roll_back`), and rollback decisions. |

Critical issue safety invariant: `open`, `acknowledged`, and `held` critical issues all remain **armed** across the store, `GET /api/issues`, and the admin queue UI. Only **`resolve`** (explicit closure) and **`roll_back`** disarm a critical issue. Every action records actor and reason in the hash-chained audit log.

## 3. Three Comparisons & Proven Drift Detection
Every completed run compares three objects side by side:
1. **Circular vs bank policy** — catches wording/period gaps between incoming regulation and written bank policy.
2. **Circular vs live rule** — catches gaps between incoming regulation and the rule running in the system.
3. **Bank policy vs live rule (drift)** — proven end to end on `main @ 0038b99` against a planted conflict between the specimen policy and the live baseline rule (caught both the action conflict and the numeric/condition differences).

Suggested Change Intents now carry **every** difference from the comparison in `current_state` and `required_state` (setting `direction = "mixed"` when differences span multiple kinds instead of only reading the first difference).

## 4. A2A Surface (`main @ 0038b99`)
- **Public Agent Card:** `GET /.well-known/agent-card.json` (JSON, unauthenticated, A2A v1.0 shape) advertising **14 skills** covering intake/control, extraction, verification/grounding, debate, three-way comparison/drift, gaps/change intents, audit verification, page inspection, rule registry/drafts, rule lifecycle/rollout, bank policy store, rulebook monitoring, compliance issues, and per-role overview/metrics.
- **Authentication:** `bearerAuth` (`A2A_BEARER_TOKEN`, optional `A2A_BEARER_TOKEN_EXPIRES_AT`, `A2A_BEARER_ROLE=analyst`) side by side with `sessionCookie`. Missing, wrong, or expired tokens return HTTP `401` JSON-RPC errors. A bearer token is never a role bypass; mutations enforce role checks and write to the actions log.
- **Streaming:** `message/stream` emits server-sent JSON-RPC frames with final `statusUpdate.metadata.telemetry`.
- **Public URL intake:** `https://` only, DNS resolution and IP validation at every redirect hop (blocking private, loopback, link-local, and cloud metadata ranges), bounded redirects/size/time, magic-byte PDF verification, and single-hop HTML-to-PDF link extraction. Reuses the exact upload validation, hashing, and duplicate-detection path.
- **Telemetry:** Per-request `metadata.telemetry` omits unmeasured fields (no artificial zeros), emits real `duration_ms`, and keeps `models_used` aliased (`A2A_EXPOSE_MODEL_NAMES=0`). `estimated_cost_usd` is a **placeholder estimate**, not a measured cloud bill.
- **Known external block:** `rbidocs.rbi.org.in` returns an anti-bot challenge (`HTTP 200` script page to bare clients; `HTTP 418` to browser user agents). We chose **not** to bypass anti-bot protection; RBI PDFs behind that host must be downloaded in a browser and uploaded directly. The example NPCI PDF URL fetches and completes end to end.

## 5. What Is Demonstration Data
- The bank entity, demo borrowers, simulated decision history, bank profile, baseline rules, and obligations in force are synthetic demonstration data created by seeding commands (`src.mockbank.seed`).
- No real customer records or live banking transactions exist in this repository.

## 6. What Is Not Built
- **Handover notifications:** Nobody is notified by email, Slack, or push when a task moves to the next role; a person discovers waiting work by opening the relevant screen.
- Persistent warm worker pool (each analysis currently starts a fresh worker process).
- Full database parity for secondary stores (issues and rules remain file-backed in some paths).
- Official per-service billing citations (cost figures remain placeholder estimates).
- Free-tier cloud hosting deployment (out of scope).

## 7. Evidence Separation

### Run (Verified Directly)
- **Full live demo rehearsal on `main @ 0038b99` (`r-60067ef40d84dfda`, `36.5 s`):** all three comparisons ran and detected the planted conflicts including policy-vs-rule drift; `CH-001` carried action, numeric, and condition differences; draft `v8`, backtest, all three Gate 2 signatures, and shadow start succeeded; reporting a critical issue armed the queue; **`hold` kept `armed=True` and `queue.armed=True`**; **`resolve` released both to `False`**.
- **A2A live check on merged `main`:** Agent Card returned `HTTP 200` with 14 skills and streaming enabled; unauthenticated call returned `401`; valid bearer call returned `200`; `9/9` sample prompts returned `HTTP 200` (`docs/a2a-sample-prompts.md`); NPCI public PDF URL fetched and completed (`r-7be4f94b183ae5cd`).
- **Targeted tests on `main @ 0038b99`:** `tests/test_issues/`, `tests/test_rollout/test_issues_adapter.py`, `tests/test_api/test_issues_api.py`, `tests/test_api/test_issue_rollback.py`, `tests/test_agents/test_a6_narrative.py` — `32/32` passed; `test_issues.py` `10/10` passed after `queue.armed` fix; `tests/test_api/test_a2a.py` + `tests/test_api/test_url_fetch.py` — `32/32` passed; `tests/db/test_golden_and_postgres.py` — `58/58` passed solo; `tests/test_e2e/test_lifecycle_over_http.py` — `15/15` passed; web unit tests — `127/127` passed (`adminDashboard.test.tsx` `16/16` after button label update); web production build passed.
- **Forensic PDF & double-read check:** confirmed both specimen documents match the extracted `F-001`, `F-002`, `F-003` values verbatim, and confirmed the double-read check rejects mismatched values.

### Read (Inspected, Not Modified)
- Verified `src/agents/client.py:547` already passes `slot=self.slot` (confirming `fix/persist-llm-records` could be closed without losing the fix).
- Inspected all nine deleted remote branches before deletion.
- Resolved A2A telemetry gaps cleanly inside `src/api/`:
  - `total_tokens` now sums the recorded combined `tokens` field (split `input_tokens`/`output_tokens` stay omitted rather than invented).
  - `models_used` now resolves real aliased model identifiers from `artifact["models"][slot]` (never bare slot names; omitted if unrecoverable) and is allowed through sanitisation only inside `metadata.telemetry` when every entry matches the safe alias format.
  - Task `duration_ms` now reports the task's actual elapsed execution time (omitted if unmeasured, never an artificial zero).
  - `estimated_cost_usd` remains explicitly documented as a placeholder estimate.

### Verified in CI (Not Run Locally)
- **Browser end-to-end suite (`chromium` and `firefox`):** **Passed in GitHub Actions CI** on `main @ 0038b99` (run `51997321557`: `Browser (chromium): success`, `Browser (firefox): success`). Could not be completed locally on this Windows workstation because the expected browser revision is absent.

### Not Verified
- **Safari, Edge, and screen-reader accessibility testing:** Not verified.
- **Cloud hosting deployment (free tier):** Not verified (out of scope).
- **Pre-existing environmental / unrelated items:**
  - The 51 environmental failures noted in earlier full-suite comparisons are environment-dependent (remote database/optical-reading fixtures/missing local weights), not regressions introduced by A2A or the final fixes.
  - One pre-existing lint error remains in `web/tests/studio.test.tsx:77:16`.
