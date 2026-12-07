# Track B — End-to-End Workflow Stabilization Report

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Branch:** `track-b/fix-layer3-flow`  
**Date:** 2026-12-07

---

## 1. Original Architecture & Execution Flow
`ClauseRegistry` → Layer 0 (`BankProfile` + `HybridIndex`) → Layer 3 (`A1` / `ContextPack` -> `A2`, `C1` on both, `C3` comparator) → `VerifiedObligationRegistry` → Layer 4 (`build_predicate()`, `C4` 3-valued AST, OCR gate `can_auto_pass()`/`requires_human_verification()`, conditional `A3 -> A4 -> A5` debate) → Layer 5 (`HybridIndex` retrieval → `check_conflicts()` → `obligation_to_normalised()` → `C5` 3-way diff with `policy_vs_rule` DRIFT → `A6` non-executable `ChangeIntent`) → Layer 6 (`Findings`, Gate 1 Decision 1 & 2, `submit_correction()`) → `C6 AuditLog`.

## 2. Confirmed Root Causes Fixed
1. **`C3` Subject-Only Pairing Defect (`src/checks/c3_comparator.py`):** `SequenceMatcher` (`>= 0.45`) on `subject` failed to pair `A1` object-level subjects (`"Pre-payment charges on floating rate..."`) with `A2` actor-level subjects (`"Banks"` / `"bank"`), yielding `0.0` agreement.
2. **Unhandled `AgentError` on C3 Retry (`src/orchestrator/machine.py`):** `self.a1.run(batch, disagreement_hint=summary)` in the C3 retry loop lacked `try ... except AgentError:` handling.
3. **Partial Progression & Registry Consumption (`src/orchestrator/machine.py`, `registry.py`, `pipeline.py`):** Layer 3 lacked partial promotion of independently agreed obligations when another obligation was disputed, and `TrackBOrchestrator` iterated `l3.verified_obligations` directly rather than `l3.verified_registry.all_latest()`.
4. **Call-Time Model Resolution (`scripts/track_b_e2e.py`):** `res.model_ids` was populated only from static config before running rather than updated from `llm_records` after execution.

## 3. Files Inspected & Modified
- **Inspected:** `docs/track-b-root-cause-audit.md`, `docs/track-b-run.md`, `storage/track_b_run.json`, `docs/track-b.md`, `docs/PROMPT_INTEGRATION.md`, `src/orchestrator/*`, `src/checks/*`, `src/report/*`, `src/agents/*`, `src/contracts/*`, `config/models.toml`, `scripts/track_b_e2e.py`.
- **Modified:**
  - `src/checks/c3_comparator.py` (structured identity matching with actor-vs-subject distinction, quote evidence containment, threshold/condition/date weighting, comparator alias normalisation, conservative ambiguity guard, and subject `FieldConflict` preservation)
  - `src/orchestrator/registry.py` (`UnresolvedObligation`, `record_rejected()`, `record_unresolved()`)
  - `src/orchestrator/machine.py` (C3 retry `AgentError` handling, partial progression promoting only agreed obligations while preserving disputed/rejected entries)
  - `src/orchestrator/pipeline.py` (consumes `l3.verified_registry.all_latest()`, allows partial progression when `verified_obligations` is non-empty while preserving escalations)
  - `scripts/track_b_e2e.py` (updates `res.model_ids` from call-time `llm_records` without mutating `config/models.toml`)
  - `tests/test_agents/test_a2_c3.py` (8 regression tests covering actor-vs-object subjects, distinct regulated subjects with equal action/threshold, same-clause 1-to-1 pairing, actions, dates, and ambiguity)
  - `tests/test_orchestrator/test_end_to_end_stabilization.py` (7 end-to-end integration tests for Scenarios A–G)

## 4. Component & Scenario Results (Mocked Deterministic Integration)
- **C3 Matching (`tests/test_agents/test_a2_c3.py`):** `8 passed` — actor-vs-object pairs match via evidence while genuinely different regulated subjects (`"MSE floating rate term loans"` vs `"Individual housing loans"`) do not match.
- **Layer 3 Error Handling & Partial Progression:** Timeout/`AgentError` during C3 retry is caught, marked `BLOCKED`, audited, and escalated (`kind="technical"`) without promoting unverified obligations; partial agreement promotes only agreed obligations to `VerifiedObligationRegistry` while recording disputed obligations in `unresolved_entries()`.
- **C4, Layer 5, A6, Debate, Gate 1 & C6:**
  - **Scenario A (Applicable + Drift):** `TRUE` → `VerifiedObligationRegistry` → `C5` (`policy_vs_rule` DRIFT) → `A6` (`executable=False`) → `A3->A4->A5` debate (`ruling="applies"`) → `Finding` + `audit_verified=True`.
  - **Scenario B (Non-applicable `FALSE`):** `C4` returns `FALSE` (`requires_compliance_signoff=True`) → `Finding` visible with `0` `ChangeIntent`s.
  - **Scenario C (`UNKNOWN` applicability):** Missing profile field → `unknown_data` `Escalation`, `0` `Findings`, `0` `ChangeIntent`s.
  - **Scenario D (Conflicting obligation):** `check_conflicts()` exits before `diff_forms()` → conflict `Finding` with `0` `ChangeIntent`s (`structural_diff` absent from audit).
  - **Scenario E (OCR-sourced obligation):** `C4` remains `TRUE`; `requires_human_verification=True`, `can_auto_pass=False`, `low_confidence` `Escalation` raised.
  - **Scenario F (Retry `AgentError` & Partial Progression):** Retry `AgentError` handled safely (`BLOCKED` + `technical` escalation); partial run promotes 1 agreed obligation and escalates 1 unresolved obligation.
  - **Scenario G (Gate 1 & C6 Governance):** Decision 1 & Decision 2 emit separate audit events; `submit_correction()` creates `version=2` + gold entry; `verify_chain() == True`; SQL `UPDATE`/`DELETE` blocked by triggers.

## 5. Remaining Issues & External Dependencies
- **Track A (`src/ingestion/`, `src/docintel/`):** Real PDF registries for MSME Amendment, UCB Credit Facilities, and Rasterised OCR Amendment remain pending Track A delivery (`MISSING_TRACK_A_INPUT`).
- **Model Diversity (`config/models.toml`):** On NVIDIA NIM, `a2` primary `moonshotai/kimi-k3.1-pro` fell back to `nvidia/nemotron-3-ultra-550b-a55b` (shared with `a5` primary, though distinct from `a1` `minimaxai/minimax-m3.1-flash`).

## 6. Overall Verdict
The complete standalone Track B workflow (`ClauseRegistry → Layer 0 → A1/A2 → C1/C3 → VerifiedObligationRegistry → C4 → C5 → A6 → Layer 6 → Findings → Gate 1 → C6 Audit`) is **stabilized and end-to-end verified** on synthetic and mocked deterministic inputs; real-document integration remains gated on Track A delivery (`M1`–`M4`).
