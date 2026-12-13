# Track B (Maadu) — Final Submission Document

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Team:** Green Sync Innovators  
**Track Owner:** Maadu — Track B  
**Repository:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`

---

## 1. Project Overview
The *Regulatory Circular to Live Rule Engine* ingests RBI regulatory circulars, extracts verifiable compliance obligations, determines bank-specific applicability, compares circular requirements against bank policies and active rules, detects policy-vs-rule drift, and routes non-executable `ChangeIntent` proposals and risk-scored `Findings` to Compliance reviewers under an immutable audit trail.

## 2. Track B Responsibilities (Maadu)
Maadu owns **Layers 0, 3, 4, 5, 6, Orchestrator, C6 Audit, Evaluation, and Operations Console**:
- **Layer 0 (`src/knowledge/`):** `BankProfile`, `OllamaLocalEmbedder` / `LocalBGEEmbedder`, `HybridIndex`, `load_policy()`.
- **Layer 3 (`src/agents/a1_extractor.py`, `a2_verifier.py`, `src/checks/c1_grounding.py`, `c3_comparator.py`):** Structured extraction, exact quote grounding, isolated blind verification, and normalised comparison.
- **Layer 4 (`src/checks/c4_applicability.py`, `src/agents/a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`):** Three-valued applicability AST evaluation, OCR/scanned gate enforcement, and conditional debate.
- **Layer 5 (`src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`):** Deterministic three-way diff, DRIFT separation, conflict detection, and non-executable `ChangeIntent`.
- **Layer 6 (`src/report/*`, `src/ui/app.py`):** Risk scoring, `Findings` assembly, PyMuPDF `bbox` PDF highlighting, `RunStore` persistence, separate Gate 1 Decision 1 & Decision 2 controls, and gold-set correction routing.
- **Cross-Cutting (`src/agents/base.py`, `client.py`, `src/orchestrator/*`, `src/audit/c6.py`, `tests/eval/`):** NIM client, 35 RPM limiter, disk cache, `Envelope`/`ContextBroker`/`SpanQueue`/`PipelineMachine`/`Watchdog`, `C6 AuditLog`, and B10 evaluation/mutation suite.

## 3. Overall Architecture
Track B implements a deterministic state-machine pipeline (`TrackBOrchestrator` + `PipelineMachine`) over frozen Pydantic v2 contracts (`src/contracts/`). All external LLM calls pass through a single account-wide `AccountRateLimiter` and SHA-256 disk cache (`LLMClient`). Track A (`src/ingestion/`, `src/docintel/`, `C2`) is isolated behind `src/docintel/api.py` (`process_document`, `build_context_pack`).

## 4. Six AI Agents & Their Roles
1. **`A1 · Extractor` (`src/agents/a1_extractor.py`, slot `a1`):** Extracts one obligation per requirement with `clause_index` and verbatim `quote`.
2. **`A2 · Blind Verifier` (`src/agents/a2_verifier.py`, slot `a2`):** Receives only `ContextPack` (`A2BlindVerifier.run(pack)`); structurally isolated from `A1` and uses a different model family.
3. **`A3 · Advocate` (`src/agents/a3_advocate.py`, slot `mid`):** Argues applicability on debate-triggered clauses.
4. **`A4 · Challenger` (`src/agents/a4_challenger.py`, slot `mid`):** Challenges `A3`'s argument via `ContextBroker` (`span:<a3>`).
5. **`A5 · Adjudicator` (`src/agents/a5_adjudicator.py`, slot `a5`):** Issues a **recommendation only** after reading `A3` and `A4` spans.
6. **`A6 · Gap Analyst` (`src/agents/a6_gap_analyst.py`, slot `mid`):** Explains deterministic `C5` diffs and emits non-executable `ChangeIntent` (`executable: Literal[False] = False`).

## 5. Deterministic Validation Components
- **`C1` (`src/checks/c1_grounding.py`):** Exact quote lookup via `ClauseRegistry.find_quote()` (whitespace normalisation only, 0 fuzzy matching, 0 retries on rejection).
- **`C3` (`src/checks/c3_comparator.py`):** Normalises Indian currency/grouping (`₹20 lakh` == `₹20,00,000`), percentages, and ISO dates; flags `FieldConflict` and one-sided obligations (2-retry ceiling).
- **`C4` (`src/checks/c4_applicability.py`):** Restricted `ast.parse` 3-valued evaluator (`TRUE`/`FALSE`/`UNKNOWN`, never `eval()`, rejects malicious ASTs, never defaults missing fields to `FALSE`), plus `can_auto_pass()` OCR/scanned floor.
- **`C5` (`src/checks/c5_diff.py`):** Deterministic 3-way structural diff (`circular_vs_policy`, `circular_vs_rule`, `policy_vs_rule`) and active-obligation conflict detection.

## 6. BankProfile and HybridIndex
- **`BankProfile` (`src/knowledge/profile.py`):** Typed `ProfileField` entries with `as_of` historical replay and `synthetic_kvb_profile()`.
- **`HybridIndex` (`src/knowledge/index.py`):** Single SQLite store combining FTS5 keyword search and cosine vector similarity via Reciprocal Rank Fusion (`RRF`), with `kb_meta.embedding_backend` mismatch protection and `rebuild=True` clean rebuild.
- **`load_policy()` (`src/knowledge/loader.py`):** Lazily calls `src.docintel.api.process_document(pdf_path, DocType.POLICY)`, validates `(DocumentRecord, ClauseRegistry)` Pydantic v2 models, enforces `DocType.POLICY`, and propagates Track A errors without synthetic fallbacks.

## 7. Local BGE-M3 and NVIDIA NIM Configuration
- **NVIDIA NIM (`config/models.toml`):**
  - `a1`: `minimaxai/minimax-m3.1-flash` (fallback `mistralai/mistral-large-4-1t-a52b`), `temperature=0.0`
  - `a2`: `moonshotai/kimi-k3.1-pro` (fallback `nvidia/nemotron-3-ultra-550b-a55b`), `temperature=0.0`
  - `a5`: `nvidia/nemotron-3-ultra-550b-a55b` (fallback `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`), `temperature=0.0`
  - `mid`: `minimaxai/minimax-m3.1-flash` (fallback `nvidia/nemotron-3.5-lightning-30b-a3b`), `temperature=0.0`
- **Local Embeddings:** Primary `OllamaLocalEmbedder("bge-m3")` (`ollama:bge-m3`, `1024`-dim via `http://localhost:11434/api/embed`), with `ollama:qwen3-embedding:0.6b` (`1024`-dim) preserved as an explicit local alternative. Policy text never leaves the machine.

## 8. Orchestration, Escalation, and C6 Audit
- **`ContextBroker` (`src/orchestrator/broker.py`):** Enforces `context_scope` in Python (`ScopeViolation` on `A2` accessing `A1` or raw clauses).
- **`SpanQueue` (`src/orchestrator/queue.py`):** Idempotency-key replay without re-execution.
- **`PipelineMachine`, `Escalation`, `Watchdog` (`src/orchestrator/machine.py`, `escalation.py`, `watchdog.py`):** Enforces C1 0-retry, C3 2-retry ceiling -> `Escalation` bundle (`quote`, `page`, `bbox`, both answers), frozen-span detection, SLA tiers (`-14d`, `-7d`, `-2d`, past), and blocking halt.
- **`C6 AuditLog` (`src/audit/c6.py`):** SHA-256 `prev_event_hash` -> `event_hash` chain with SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers (`trg_audit_no_update`, `trg_audit_no_delete`).

## 9. Three-Way Comparison and DRIFT Detection
`C5` computes `circular_vs_policy`, `circular_vs_rule`, and `policy_vs_rule` separately. `policy_vs_rule` differences are flagged as **DRIFT** (`diff.has_drift == True`) and surfaced in a dedicated DRIFT section in both `TrackBRunResult` and the UI, before `A6GapAnalyst` generates human-readable, non-executable `ChangeIntent` records.

## 10. Findings Dashboard and PDF Evidence
- **`src/report/risk.py` & `findings.py`:** Deterministic 0–100 risk score, risk-sorted `Finding` list, `source_kind` (`NATIVE`/`OCR`), `min_confidence`, `verified_by`, `Predicate`/`Applicability`, `DebateResult`, and PyMuPDF `render_highlighted_page()` PNG rendering at exact `(page, bbox)`.
- **`src/ui/app.py`:** Dark-first Streamlit Operations Console with Live Run Console, Findings Dashboard, separate DRIFT view, and 2-click PDF provenance highlight.

## 11. Gate 1 Decisions
Gate 1 separates:
- **Decision 1 (`record_decision_1`):** *"Are these findings correct?"* (`accepted`/`rejected`, audited as `gate1_decision_1_accept_findings`).
- **Decision 2 (`record_decision_2`):** *"Authorise Phase 2?"* (`authorised`/`not_authorised`, separate C6 event).
- **Correction Routing (`submit_correction`):** Attributes component error, creates a new `Obligation` version, appends to `tests/fixtures/gold/obligations.jsonl`, and persists to `RunStore` + `AuditLog`.

## 12. Complete E2E Workflow
`TrackBOrchestrator.run()` (`src/orchestrator/pipeline.py`) computes a canonical SHA-256 input fingerprint (`tr-<12hex>`), executes `PipelineMachine` (Layer 3), enforces OCR/scanned gates and `C4` 3-valued evaluation + conditional `A3->A4->A5` debate (Layer 4), queries `HybridIndex` + runs `C5` & `A6` (Layer 5), assembles risk-sorted `Findings` (Layer 6), persists `TrackBRunResult` via `RunStore`, and verifies `AuditLog.verify_chain()`.

## 13. Three Execution Modes (`scripts/track_b_e2e.py`)
1. **`--mode offline` (`DETERMINISTIC_TEST`):** Test-controlled offline adapters, `0` network calls, `tr-a25040793f0c`, `2` verified obligations, `2` findings (`2` DRIFT), `audit_verified=true`.
2. **`--mode live` (`LIVE_NIM`):** Live NVIDIA NIM execution (`12` LLM calls: `3` external calls + `9` cache hits on recorded run, `2` findings, `2` DRIFT, `audit_verified=True`).
3. **`--mode replay` (`USER_CONFIRMED_PHYSICAL_OFFLINE`, `CACHE_HIT`):** Replays warm SHA-256 disk cache with network disconnected (`12/12` cache hits, `0` external calls, identical findings, `audit_verified=True`).

## 14. Testing and Validation Results
- **Full `pytest` suite (`--basetemp=storage/.pytest_tmp`):** **77 passed in 88.12s** (0 failures, 0 skips).
- **Knowledge & B6 suite (`tests/test_knowledge`):** **17 passed in 24.03s** (including live `ollama:bge-m3`).
- **Ruff lint (`ruff check src tests config scripts`):** **All checks passed!**
- **Ruff format (`ruff format --check src tests config scripts`):** **94 files already formatted**.
- **Diff hygiene (`git diff --check`):** exited `0`.
- **Ultimate Reclassification Audit:** **182 / 182 (100.00%)** Track B functional criteria **PASS**.

## 15. Security and Local Execution
- `.env`, `.venv/`, and `storage/` are excluded by `.gitignore`.
- Zero `eval()` calls in application code (`C4` uses `ast.parse`), zero `needs_human` references in `src/agents/prompts/`, and zero credentials in tracked docs/source.
- Local embeddings (`ollama:bge-m3`) keep bank policy text on the local machine.

## 16. Known Limitations
1. Prototype uses SQLite `BEFORE UPDATE`/`BEFORE DELETE` triggers (`src/audit/c6.py`); production PostgreSQL `REVOKE UPDATE, DELETE` role grants apply at deployment.
2. Direct Hugging Face `sentence-transformers` download of `BAAI/bge-m3` failed (`WinError 10054`); satisfied via permitted local `ollama:bge-m3`.
3. High-volume 6-agent concurrency (48 calls under 35 RPM limiter) is verified via `MOCKED_TEST` + 4-slot `LIVE_NIM` smoke test to protect NVIDIA free-tier quota.
4. Track B tests use clearly labelled synthetic RBI/KVB fixtures (`*_synthetic*`).
5. **Frozen Phase 1 OCR limitation (`docTR` + `RapidOCR`):** On a scanned RBI circular (`rbi_msme_amendment_2026_scanned.pdf`), the frozen Phase 1 OCR path fails C1 grounding on 4 of 7 canonical quotes, mainly by corrupting `₹` (`R20 lakh`, `20 lakh`, `R25 lakh`) on page 1 and dropping a middle clause line on page 2.
6. **Degraded-scan quality (`§4.4`) & Gate B0 scope:** Gate B0 C1 re-grounding evidence (`7/7` quotes under `ocria-nano`) comes from 7 quotes on one clean synthetic scan (`rbi_msme_amendment_2026_scanned.pdf`) — directional rather than a statistical benchmark; real-world degraded camera/scanner circulars (§4.4) remain UNTESTED until supplied.
7. **OCR weight licence & Paddle retirement:** OCR weights `ocria-nano` are under a modified Open RAIL-M licence: free for research, personal use and organisations under USD 2M revenue and funding. Production use by a larger organisation needs a commercial licence. The system runs fully on the Apache-2.0 RapidOCR path by changing one config value (`OCR_PRIMARY=rapidocr`). *(The earlier `"OCR_ENABLE_PADDLE must stay off"` constraint was retired 14 Dec 2026 — Paddle removed, protobuf unpinned.)*

## 17. Separate Project Status & Track A Integration Boundary
- **Track B:** Functional assignment audited as **182 / 182 PASS** (**TRACK B FUNCTIONALLY COMPLETE WITH DOCUMENTED ENVIRONMENT LIMITATIONS**).
- **Track A:** Owned independently by Susai (`src/ingestion/`, `src/docintel/`, `C2`); untouched by Track B.
- **M1–M4:** Pending joint integration.
- **Phases 2–6:** Designed in `Architecture_v4.pdf`, not implemented.
- **Git Delivery:** Intentionally uncommitted/unpushed (`main` unborn, 0 commits/branches/PRs) per freeze instructions.

## 18. Future `M1`–`M4` Integration Checklist
- [ ] **M1:** Joint PR & Pydantic v2 contract review across `src/contracts/` and `docs/INTERFACE_CONTRACT.md`.
- [ ] **M2:** Connect Susai's `src/ingestion/` and `src/docintel/api.py` (`process_document`, `build_context_pack`).
- [ ] **M3:** Verify `C1` exact `find_quote()` and `offsets` round-trip on real Track A PDFs + `A2` isolation tests.
- [ ] **M4:** Create and run `scripts/integrate.py` end-to-end from real PDF to `ChangeIntent`, verify `src/ui/app.py` 2-click PDF `bbox` highlight and `C6` chain, and run combined Track A + Track B `pytest` & `ruff`.
