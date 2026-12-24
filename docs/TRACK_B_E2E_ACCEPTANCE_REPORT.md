# Track B (Maadu) — End-to-End Acceptance Report

**Date:** 2026-12-06  
**Entry Point:** `scripts/track_b_e2e.py` (`TrackBOrchestrator` + `RunStore` + `C6 AuditLog` + `src/ui/app.py`)  
**Frozen Contract Status:** `INTERFACE_CONTRACT.md` & `src/contracts/` untouched; Track A (`src/ingestion/`, `src/docintel/`) untouched; `M1`–`M4` pending.

---

## 1. Three Mandatory Execution Modes — Actual Results

| Mode | Command | Result |
|---|---|---|
| **Mode 1 · Deterministic Offline** | `.\.venv\Scripts\python.exe -m scripts.track_b_e2e --mode offline` | `trace_id=tr-a25040793f0c`, `verified_obligations=2`, `debates=['tr-a25040793f0c::ob-1']`, `findings=2`, `drift_findings=2`, `audit_verified=True` (test-controlled adapters, 0 network) |
| **Mode 2 · Live Service B** | `.\.venv\Scripts\python.exe -m scripts.track_b_e2e --mode live` | *(Historical pre-fingerprint baseline `trace_id=tr-e2e-live-replay`)* `verified_obligations=2`, `rejected_quotes=0`, `debates=['tr-e2e-live-replay::ob-1']`, `findings=2`, `drift_findings=2`, `llm_calls=12`, `audit_verified=True` |
| **Mode 3 · Warm-Cache Replay** | `.\.venv\Scripts\python.exe -m scripts.track_b_e2e --mode replay` (no-network sandbox / physical offline) | *(Historical pre-fingerprint baseline `trace_id=tr-e2e-live-replay`)* `llm_calls=12`, **`cache_hits=12`**, `external_calls=0`, `findings=2`, `drift_findings=2`, `audit_verified=True` |

---

## 2. Defect Found & Fixed During E2E Acceptance
- **Defect:** `TrackBOrchestrator` initially generated a fresh random `trace_id` on every `--mode replay` call, changing `obligation_id` inside `A3Advocate`'s prompt and causing a cache miss on `A3` during offline replay.
- **Interim Fix (Historical):** An initial interim patch used `trace_id="tr-e2e-live-replay"` (recorded in the historical Mode 2 / Mode 3 baseline above).
- **Final Implementation:** `scripts/track_b_e2e.py` now resolves `trace_id` via `compute_input_fingerprint()` in `src/orchestrator/pipeline.py`, generating a deterministic `tr-<12hex>` ID from the canonical SHA-256 hash of `document_id`, `(clause_id, text)` pairs, `BankProfile` fields/versions/`as_of`, `policy_forms`, `rule_forms`, `predicates`, and `model_ids`. Identical inputs preserve live/replay cache parity while different circulars, profiles, policies, or rules never collide.

---

## 3. Milestone B1–B11 Final Acceptance Status

| Milestone | Status | Notes |
|---|---|---|
| **B1 · Model client, cache, Service B key** | **PASS** | Live Service B calls on all 4 slots, distinct `A1` (`model-a`) vs `A2` (`model-f`) families, 35 RPM sliding-window limiter |
| **B2 · Envelope, broker, queue, C6** | **PASS** | `ScopeViolation` on A2+A1, `SpanQueue` idempotency, SHA-256 `AuditLog` + SQLite triggers (Postgres `REVOKE` noted for prod) |
| **B3 · A1 & C1 grounding** | **PASS** | Live + offline extraction, exact `find_quote()`, 0 fuzzy matching, 0 retries on failure |
| **B4 · A2 & C3 comparator** | **PASS** | `A2BlindVerifier.run(ContextPack)` only, Indian unit normalisation, conflict & one-sided diffs |
| **B5 · Machine, escalation, watchdog** | **PASS** | Technical `BLOCKED`, C3 2-retry ceiling, `Watchdog`, SLA tiers, blocking escalations halt progression |
| **B6 · Layer 0 Track B-owned** | **PASS** | `local-service:embedding-model-a` (1024-dim) + `embedding-model-b` alt, persistence/reload, `kb_meta` backend guard, `as_of` replay, hardened `load_policy()` Pydantic v2 consumer + Tests A–G + B6->C5->ChangeIntent (`tests/test_knowledge` 17/17) |
| **B6 · Real Track A PDF integration** | **BLOCKED / PENDING** | Awaits Susai's `src.docintel.api.process_document` implementation and real policy registry output |
| **B7 · C4 & A3–A5 debate** | **PASS** | Restricted AST (`TRUE`/`FALSE`/`UNKNOWN`), `build_predicate()`, conditional `A3->A4->A5`, OCR floor |
| **B8 · C5 diff & A6 gap analyst** | **PASS** | 3-way diff with `policy_vs_rule` DRIFT separate, conflict routing, non-executable `ChangeIntent` |
| **B9 · Risk, dashboard, PDF, Gate 1** | **PASS** | `RunStore` persistence loaded by `src/ui/app.py`, PyMuPDF `bbox` PNG highlight, separate Decision 1 & 2, gold-set correction |
| **B10 · Gold set & mutations** | **PASS** | 12-case `obligations.jsonl`, `precision=recall=F1=1.0`, threshold/exception/*shall*->*may* mutations caught |
| **B11 · Hardening & offline demo** | **PASS (free-tier scope noted)** | Physical offline demo, 4-slot fallbacks, 48-call 6-agent 35 RPM limiter test, and `12/12` warm-cache replay |
| **M1–M4 · Track A Integration** | **BLOCKED (awaiting Track A)** | Pending Susai's `src/ingestion/`, `src/docintel/api.py`, and real registries |
