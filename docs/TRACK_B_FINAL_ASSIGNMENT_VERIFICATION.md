# Track B (Maadu) — Final Assignment Verification Report

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Team:** Green Sync Innovators  
**Assigned Role:** Maadu — Track B (Layers 0, 3, 4, 5, 6, Orchestrator, C6 Audit, Evaluation, Operations UI)  
**Repository:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`  
**Verification Mode:** Strict Audit-Only (no source, test, config, contract, or Track A files modified)

---

## 1. Audit Scope & Execution Mode Legend

This verification compares every Track B requirement in `docs/00_START_HERE.md`, `docs/PROJECT_OVERVIEW.md`, `docs/INTERFACE_CONTRACT.md`, `docs/PROMPT_Maadu.md`, `docs/PROGRESS_Maadu.md`, `docs/REPO_GUIDE.md`, and `docs/PROMPT_INTEGRATION.md` against actual source code and observed execution evidence.

| Tag | Meaning |
|---|---|
| `LIVE_Service B` | Executed against live Service B endpoints (`service-b.example`) |
| `CACHE_HIT` | Replayed deterministically from local SHA-256 LLM disk cache (`external_calls=0`) |
| `LOCAL_SERVICE` | Executed against local Local service server (`http://localhost:11434/api/embed`) |
| `DETERMINISTIC_TEST` | Executed offline using deterministic/test-controlled adapters |
| `MOCKED_TEST` | Executed with mocked LLM/API transports or seam mocks |
| `SYNTHETIC_FIXTURE` | Executed against labelled synthetic RBI/KVB fixtures (`*_synthetic*`) |
| `TRACK_A_PENDING` | Blocked on Susai's Track A (`src/ingestion/`, `src/docintel/api.py`, real registries) |
| `USER_CONFIRMED_PHYSICAL_OFFLINE` | Verified by user in physical offline replay (`12/12` cache hits, 0 external calls) |

---

## 2. Group A — Track B Assigned Requirements Matrix (`B1`–`B11`)

| Milestone | Requirement Summary (`PROMPT_Maadu.md`) | Source Evidence | Test Evidence | Execution Mode Tags | Status |
|---|---|---|---|---|---|
| **B1 · Model Client, Cache, Service B Key** | standard chat-API-compatible `LLMClient` for 4 slots (`a1`, `a2`, `a5`, `mid`), `temperature=0.0`, `A1` != `A2` model families, tenacity 3x retry, fallback switching, 1-retry schema repair, SHA-256 disk cache, ~35 RPM account-wide limiter | `src/agents/base.py`, `src/agents/client.py`, `config/models.toml`, `scripts/maadu_check_models.py` | `tests/test_agents/test_client.py` (6), `tests/test_agents/test_rate_limiter_b11.py` (5) | `LIVE_Service B`, `MOCKED_TEST`, `DETERMINISTIC_TEST` | **PASS** |
| **B2 · Envelope, Broker, Queue, C6** | `Envelope`/`Response` Pydantic v2 models, `ContextBroker` (`ScopeViolation` on A2 seeing A1), `SpanQueue` idempotency replay, append-only SHA-256 hash-chained `C6 AuditLog` | `src/orchestrator/envelope.py`, `src/orchestrator/broker.py`, `src/orchestrator/queue.py`, `src/audit/c6.py` | `tests/test_contracts/test_contracts.py` (5), `tests/test_orchestrator/test_broker_queue_audit.py` (4) | `DETERMINISTIC_TEST` (SQLite triggers used instead of Postgres `REVOKE`) | **PASS** (SQLite prototype) |
| **B3 · A1 Extractor & C1 Grounding** | `A1Extractor` extracts structured obligations with exact `source_quote` via `clause_index`; `C1` exact grounding via `ClauseRegistry.find_quote()` with 0 fuzzy matching, 0 retries, and audit logging | `src/agents/a1_extractor.py`, `src/agents/prompts/a1_extractor.md`, `src/checks/c1_grounding.py` | `tests/test_agents/test_a1_c1.py` (1), `tests/test_e2e/test_track_b_e2e.py` | `LIVE_Service B`, `DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE` | **PASS** |
| **B4 · A2 Blind Verifier & C3** | `A2BlindVerifier.run(ContextPack)` structurally isolated from A1; `C3` comparator normalises Indian amounts (`₹20 lakh` == `₹20,00,000`), %, dates; flags `FieldConflict` & one-sided items | `src/agents/a2_verifier.py`, `src/agents/prompts/a2_blind_verifier.md`, `src/checks/c3_comparator.py` | `tests/test_agents/test_a2_c3.py` (4) | `LIVE_Service B`, `DETERMINISTIC_TEST` | **PASS** |
| **B5 · Machine, Escalation, Watchdog** | `PipelineMachine` (C1 0-retry, C3 2-retry ceiling -> `Escalation` bundle with `quote`, `page`, `bbox`, both answers), technical `BLOCKED`, `Watchdog` frozen-span detection, SLA tiers, blocking halt | `src/orchestrator/machine.py`, `src/orchestrator/escalation.py`, `src/orchestrator/watchdog.py`, `src/orchestrator/pipeline.py` | `tests/test_orchestrator/test_machine_escalation.py` (4), `tests/test_e2e/test_track_b_e2e.py` | `DETERMINISTIC_TEST` | **PASS** |
| **B6 · Layer 0 Profile, HybridIndex & Policy Loader (Track B-owned)** | Typed, `as_of`-versioned `BankProfile`; local `local-service:embedding-model-a` 1024-dim embeddings + `HybridIndex` (SQLite FTS5 + vector RRF + backend guard); `load_policy()` delegates to `src.docintel.api.process_document(..., DocType.POLICY)`, validates Pydantic v2 contracts, propagates Track A errors, feeds `HybridIndex` & `C5` DRIFT | `src/knowledge/profile.py`, `src/knowledge/embed.py`, `src/knowledge/index.py`, `src/knowledge/loader.py` | `tests/test_knowledge/test_knowledge.py` (4), `tests/test_knowledge/test_embedders.py` (4), `tests/test_knowledge/test_loader_b6.py` (9: Tests A–G + live Local service + B6->C5) | `LOCAL_SERVICE`, `DETERMINISTIC_TEST`, `MOCKED_TEST` (contract test double), `SYNTHETIC_FIXTURE` | **PASS** |
| **B6 · Real Track A PDF Integration** | Execute `load_policy()` against Susai's actual `src.docintel.api.process_document` and real policy PDF/registry | `src/docintel/api.py` (Track A) | — | `TRACK_A_PENDING` | **BLOCKED / PENDING** |
| **B7 · C4 Applicability & A3–A5 Debate** | Restricted `ast.parse` 3-valued evaluator (`TRUE`/`FALSE`/`UNKNOWN`, never `eval()`), OCR/scanned `can_auto_pass()` floor, sequential `A3 -> A4 -> A5` debate via `ContextBroker` | `src/checks/c4_applicability.py`, `src/agents/a3_advocate.py`, `src/agents/a4_challenger.py`, `src/agents/a5_adjudicator.py` | `tests/test_checks/test_c4_and_debate.py` (5), `tests/test_e2e/test_track_b_e2e.py` | `LIVE_Service B`, `DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE` | **PASS** |
| **B8 · C5 Diff & A6 Gap Analyst** | `C5` deterministic 3-way diff (`policy_vs_rule` reported separately as **DRIFT**), conflict routing to Compliance, `A6GapAnalyst` non-executable `ChangeIntent` | `src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`, `src/agents/prompts/a6_gap_analyst.md` | `tests/test_checks/test_c5_a6.py` (2) | `LIVE_Service B`, `DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE` | **PASS** |
| **B9 · Risk, Dashboard, PDF, Gate 1** | 0–100 `score()`, `Findings`, PyMuPDF `bbox` PNG highlight, `RunStore` persistence, separate Gate 1 Decision 1 & 2 persisted + C6 audited, correction -> new version + gold JSONL, Streamlit console | `src/report/risk.py`, `src/report/findings.py`, `src/report/store.py`, `src/report/demo_workflow.py`, `src/ui/app.py` | `tests/test_report/test_report_b9.py` (2), `tests/test_report/test_demo_workflow_ui.py` (2), `tests/test_e2e/test_track_b_acceptance_fixes.py` (7) | `DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE` | **PASS** |
| **B10 · Gold Set & Mutation Tests** | 12-case `obligations.jsonl` gold set, `score_extraction()` (precision, recall, F1, threshold exact match), JSONL scoreboard, 3 mutation checks (threshold, exception, *shall* -> *may*) | `tests/eval/run.py`, `tests/fixtures/gold/obligations.jsonl` | `tests/eval/test_eval_and_mutations.py` (4) | `DETERMINISTIC_TEST` | **PASS** |
| **B11 · Hardening, Limiter, Offline Demo** | Physical offline demo, real-LLM warm-cache warmup + offline replay, 4-slot fallbacks, 35 RPM sliding-window limiter, `docs/track-b.md` aligned with `config/models.toml` | `scripts/track_b_e2e.py`, `scripts/maadu_demo_offline.py`, `scripts/maadu_warm_cache_demo.py`, `docs/track-b.md` | `tests/test_orchestrator/test_offline_and_fallback_b11.py` (2), `tests/test_agents/test_rate_limiter_b11.py` (5) | `DETERMINISTIC_TEST`, `MOCKED_TEST`, `CACHE_HIT`, `USER_CONFIRMED_PHYSICAL_OFFLINE` | **PASS** (free-tier 6-agent concurrency verified via `MOCKED_TEST`) |

---

## 3. Source Code Evidence Summary

- **Model Routing (`config/models.toml`):** `a1 = "model-a"` (fallback `model-i`), `a2 = "model-f"` (fallback `model-b`), `a5 = "model-b"` (fallback `model-e`), `mid = "model-a"` (fallback `model-h`), `embed = "embedding-model-a"` (`local`).
- **C1 Grounding (`src/checks/c1_grounding.py`):** Calls `registry.find_quote(quote)` directly; returns `exact_match` or `quote_not_present_in_source` and logs to `AuditLog` with zero retries.
- **C6 Audit (`src/audit/c6.py`):** Chains SHA-256 `prev_event_hash` -> `event_hash` over canonical JSON and enforces append-only SQLite via `trg_audit_no_update` and `trg_audit_no_delete` triggers.
- **Layer 3 Machine (`src/orchestrator/machine.py`):** Enforces C1 zero-retry rejection, C3 `C3_RETRY_CEILING = 2`, and uses `_default_pack_builder` fallback when Track A `build_context_pack` is absent.
- **Layer 6 & Gate 1 (`src/report/risk.py`, `src/report/findings.py`, `src/ui/app.py`):** Computes deterministic 0–100 risk score, assembles `Finding` objects sorted descending, persists Decision 1 (`gate1_decision_1_accept_findings`), Decision 2, and `submit_correction` to both `RunStore` and `AuditLog`.
- **Policy Loader Seam (`src/knowledge/loader.py`):** `load_policy(pdf_path)` imports `src.docintel.api.process_document` and raises `DocIntelError("layer2_unavailable", ...)` if Track A is not yet present.

---

## 4. Automated & Live Execution Evidence

### 4.1 Checks Re-Executed After Final B6 Loader Completion
1. **Lint (`ruff check src tests config scripts`):** `All checks passed!` (`DETERMINISTIC_TEST`)
2. **Format (`ruff format --check src tests config scripts`):** `94 files already formatted` (`DETERMINISTIC_TEST`)
3. **Whitespace / Diff Hygiene (`git diff --check`):** exited `0` with no errors (`DETERMINISTIC_TEST`)
4. **B6 Knowledge & Loader Suite (`.\.venv\Scripts\python.exe -m pytest -v tests/test_knowledge --basetemp=storage/.pytest_tmp`):** `17 passed in 24.03s` (`LOCAL_SERVICE`, `DETERMINISTIC_TEST`, `MOCKED_TEST`).
5. **Full Pytest Suite (`.\.venv\Scripts\python.exe -m pytest -v --basetemp=storage/.pytest_tmp`):** `77 passed in 88.12s (0:01:28)` — 0 failures, 0 skips (`LOCAL_SERVICE`, `DETERMINISTIC_TEST`, `MOCKED_TEST`, `SYNTHETIC_FIXTURE`).
6. **Offline E2E Pipeline (`.\.venv\Scripts\python.exe -m scripts.track_b_e2e --mode offline`):** exited `0` with `trace_id="tr-a25040793f0c"`, `mode="offline_deterministic"`, `blocked=false`, `verified_obligations=2`, `rejected_quotes=0`, `debates=["tr-a25040793f0c::ob-1"]`, `findings=2`, `drift_findings=2`, `llm_calls=0`, `external_calls=0`, `cache_hits=0`, `audit_verified=true` (`DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE`).

### 4.2 Previously Observed Runtime Evidence (Preserved Without Unnecessary Re-Calls)
- **Service B 4-Slot Live Smoke Test (`LIVE_Service B`):** `TOTAL_REQUESTS: 4`, `PEAK_60S: 4`, `HTTP_429_COUNT: 0`.
- **Track B E2E Live Service B Run (`LIVE_Service B`):** `verified_obligations=2`, `debates=["...::ob-1"]`, `findings=2`, `drift_findings=2`, `llm_calls=12`, `audit_verified=True`.
- **Physical Offline Warm-Cache Replay (`USER_CONFIRMED_PHYSICAL_OFFLINE`, `CACHE_HIT`):** `--mode replay` executed with network disconnected produced `12/12` cache hits, `0` external calls, identical trace ID to live, `2` findings (`2` DRIFT), and `audit_verified=True`.
- **Local Local service `embedding-model-a` Retrieval (`LOCAL_SERVICE`, `SYNTHETIC_FIXTURE`):** `RELOADED_BACKEND: local-service:embedding-model-a` (`1024`-dim), synthetic KVB query ranked `SYNTHETIC-KVB-MSME-2026::para-9::c` at `#1` (`score=0.032787`).

---

## 5. Group B — Track A Dependency Matrix (`M1`–`M4`)

| Milestone | Dependency Description (`INTERFACE_CONTRACT.md` / `PROMPT_INTEGRATION.md`) | Repository State | Status |
|---|---|---|---|
| **M1 · Contract Alignment** | Merge & verify shared Pydantic v2 `src/contracts/` with Track A | `src/contracts/` untouched by Track B; Track A absent | `TRACK_A_PENDING` |
| **M2 · Ingestion & DocIntel API** | Real `src/ingestion/` and `src/docintel/api.py` (`process_document`, `build_context_pack`) | Only `__init__.py` / `ocr/` stubs in `src/ingestion/` and `src/docintel/` | `TRACK_A_PENDING` |
| **M3 · Real Registry & PDF Grounding** | Validate `C1` exact `find_quote()` & `offsets` round-trip on real Track A PDFs | Track B uses synthetic registries + `_default_pack_builder` fallback | `TRACK_A_PENDING` |
| **M4 · Joint E2E Integration** | Create & run `scripts/integrate.py` end-to-end across Track A + Track B | `scripts/integrate.py` not created pending Track A delivery | `TRACK_A_PENDING` |

---

## 6. Known Gaps, Limitations & Honest Caveats

1. **B6 Embedding Runtime (`local-service:embedding-model-a` vs HuggingFace `embedding-model-a`):** Direct `sentence-transformers` download from HuggingFace failed in this environment (`ConnectError [WinError 10054]`). `embedding-model-a` is verified locally via `LocalServiceEmbedder("embedding-model-a")` (`local-service:embedding-model-a`, `1024`-dim), with `local-service:embedding-model-b` preserved as an alternative.
2. **B2 Append-Only Enforcement:** Prototype uses SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers (`src/audit/c6.py`); production PostgreSQL `REVOKE UPDATE, DELETE` grants remain a deployment step.
3. **B11 Live Concurrency Scope:** Full 6-agent high-volume live Service B stress testing was omitted to stay within Service B's free-tier quota (~40 RPM); 40- and 48-call concurrency under the 35 RPM sliding-window limiter is proven via `MOCKED_TEST`.
4. **Synthetic Fixtures & Track A Boundary:** All Track B E2E and retrieval checks run on clearly labelled synthetic RBI/KVB fixtures; real PDF ingestion (`load_policy` / `process_document` / `build_context_pack`) is `TRACK_A_PENDING`.
5. **Out-of-Scope Phases:** Phases 2–6 (rule DSL authoring, 12-month backtest, Gate 2 sign-off, shadow mode, rollout ramp, rollback) are designed in `Architecture_v4.pdf` and explicitly excluded from Track B Phase 1 scope.

---

## 7. Security, Git & Contract Hygiene

- **Protected Files Untouched:** `docs/INTERFACE_CONTRACT.md`, `src/contracts/`, `src/ingestion/`, and `src/docintel/` remain unmodified.
- **No Unsanctioned Code Patterns:** `C4` uses `ast.parse` (zero `eval()` in application logic), agent prompts contain zero `needs_human` references, and `.env` / `.venv/` / `storage/` are excluded by `.gitignore`.
- **Git State:** Local workspace has no commits/pushes made during this audit; `git diff --check` exited `0`.

---

## 8. Final Verdict

**B6 Track B-owned functionality: PASS.**  
**B6 real Track A PDF integration: BLOCKED / PENDING.**  
**Overall Track B Status: TRACK B SUBSTANTIALLY COMPLETE, WITH SPECIFIED GAPS.**

All assigned Track B software components (`B1`–`B11`) — including the hardened `load_policy()` consumer, Pydantic v2 contract validation, `HybridIndex` retrieval, and `B6 -> C5 -> ChangeIntent` pipeline integration — are implemented, linted (`ruff`), formatted (`94 files`), and verified by the full automated test suite (`77 passed in 88.12s`, `tests/test_knowledge` `17 passed in 24.03s`), offline deterministic execution (`tr-a25040793f0c`), live Service B verification, and user-confirmed physical offline warm-cache replay (`12/12` cache hits). The remaining specified gaps are environmental or Track-A-dependent: `embedding-model-a` runs via local Local service (`local-service:embedding-model-a`) rather than direct HuggingFace weights due to `WinError 10054`, `C6` append-only uses SQLite triggers rather than Postgres grants, high-volume 6-agent concurrency is mocked to protect free-tier Service B quota, and `M1`–`M4` (real Track A PDFs via `src.docintel.api.process_document`, `build_context_pack`, `scripts/integrate.py`) await Susai's Track A delivery.
