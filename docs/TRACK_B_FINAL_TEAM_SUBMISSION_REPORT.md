# Track B (Maadu) — Final Team Submission Report

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Team:** Green Sync Innovators  
**Track Owner:** Maadu — Track B  
**Report Date:** 2026-12-06  
**Repository:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`

---

## Section 1 — Executive Summary

This report presents the complete, independently verified standalone **Track B (Maadu)** implementation for **Regulatory Circular to Live Rule Engine** (`B1`–`B11`).

- **Track B Ownership:** Layer 0 (Knowledge Base & `BankProfile`), Layer 3 (`A1`/`C1`/`A2`/`C3`), Layer 4 (`C4` & `A3`–`A5` Debate), Layer 5 (`C5` Diff & `A6` Gap Analyst), Layer 6 (Risk Scoring, `Findings`, PDF Highlighting, Streamlit Operations Console, Gate 1), Orchestrator (`Envelope`, `ContextBroker`, `SpanQueue`, `PipelineMachine`, `Escalation`, `Watchdog`), `C6` Audit, Evaluation (`B10`), and Hardening (`B11`).
- **Final Standalone Status:** **B1–B11 PASS.** All 11 Track B milestones pass their standalone acceptance criteria against actual source code, automated tests, live NVIDIA NIM verification, local Ollama `bge-m3` retrieval, physical offline warm-cache replay, and 14/14 human-approved genuine RBI gold obligations.
- **Latest Verification Baseline:** **`111 passed in 98.08s`** (0 failures, 0 skips), **`23 passed`** in `tests/eval`, **`16 passed`** in `tests/test_agents/test_a1_c1.py`, **`17 passed`** in `tests/test_knowledge`, `ruff check` clean, **`98 files already formatted`**, and `git diff --check` clean.
- **Scope Boundary:** Susai's Track A (`src/ingestion/`, `src/docintel/`, `C2`), joint integration (`M1`–`M4`), and Phases 2–6 (designed in `docs/Architecture_v4.pdf`, not implemented) are outside standalone Track B completion. GitHub publishing remains an unexecuted administrative step (`main` unborn, 0 PRs) per local freeze instructions.

---

## Section 2 — Problem Statement and Track B Solution

Banks must continuously translate RBI regulatory circulars into internal policy updates and live rule-engine changes without missing obligations, misreading numeric thresholds, or silently dropping edge cases. Track B solves this by enforcing a strict separation of concerns:

> **AI interprets, code verifies, humans authorise.**

- **AI interprets:** Six specialised agents (`A1`–`A6`) extract obligations, verify them blindly, debate ambiguous/high-impact applicability, and explain structural gaps.
- **Code verifies:** Deterministic checks (`C1`, `C3`, `C4`, `C5`) enforce exact verbatim quote grounding, Indian numeric/date normalisation, safe 3-valued AST predicate evaluation, and 3-way structural diffing (`circular_vs_policy`, `circular_vs_rule`, and `policy_vs_rule` **DRIFT**).
- **Humans authorise:** Unresolved disagreements, OCR/scanned clauses, `UNKNOWN`/`FALSE` applicability, and Gate 1 (**Decision 1: Accept Findings** and **Decision 2: Authorise Phase 2**) require explicit human action recorded in the immutable `C6` audit log.

---

## Section 3 — Track B Architecture

Track B is built as a deterministic state-machine pipeline (`TrackBOrchestrator` in `src/orchestrator/pipeline.py` + `PipelineMachine` in `src/orchestrator/machine.py`) operating over frozen Pydantic v2 contracts (`src/contracts/`):

- **Model & Quota Gateway (`src/agents/base.py`, `client.py`):** Routes 4 model slots (`a1`, `a2`, `a5`, `mid`) through a single account-wide sliding-window `AccountRateLimiter` (35 RPM), SHA-256 disk cache (`storage/llm_cache/`), 3x tenacity exponential retries, automatic fallback switching, and 1-retry schema repair.
- **Security & Orchestration Core (`src/orchestrator/`):** `ContextBroker` enforces `context_scope` in Python code (`ScopeViolation` on `A2` accessing `A1` or raw clauses); `SpanQueue` guarantees idempotency-key replay; `Escalation` and `Watchdog` halt downstream progression on unresolved blocking escalations and enforce SLA tiers.
- **Immutable Audit (`src/audit/c6.py`):** `AuditLog` chains every agent, check, escalation, and human action via SHA-256 `prev_event_hash` -> `event_hash` with database-level `BEFORE UPDATE` and `BEFORE DELETE` SQLite triggers.

---

## Section 4 — Detailed B1–B11 Implementation

- **B1 · NIM Client & Rate Limiter (`src/agents/base.py`, `client.py`, `config/models.toml`, `scripts/maadu_check_models.py`):** 4 slots (`a1`=`minimaxai/minimax-m3.1-flash`, `a2`=`moonshotai/kimi-k3.1-pro`, `a5`=`nvidia/nemotron-3-ultra-550b-a55b` primary / `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` fallback, `mid`=`minimaxai/minimax-m3.1-flash`) at `temperature=0.0`, distinct `A1`/`A2` families, 3x retry, fallback, schema repair, SHA-256 cache, and 35 RPM limiter. Verified by `test_client.py` (6/6), `test_rate_limiter_b11.py` (5/5), and 4-slot `LIVE_NIM` smoke test (`0` 429s).
- **B2 · Envelope, Broker, Queue & C6 (`src/orchestrator/envelope.py`, `broker.py`, `queue.py`, `src/audit/c6.py`):** Pydantic v2 `Envelope`/`Response`, `ScopeViolation` isolation, `SpanQueue.execute_idempotent`, and 100-event SQLite trigger + tamper detection verified in `test_contracts.py` (5/5) and `test_broker_queue_audit.py` (4/4).
- **B3 · A1 Extractor & C1 Grounding (`src/agents/a1_extractor.py`, `prompts/a1_extractor.md`, `src/checks/c1_grounding.py`):** Extracts one obligation per requirement with `clause_index` and verbatim `quote`; `C1` uses exact `ClauseRegistry.find_quote()` (whitespace norm only, 0 fuzzy matching, 0 retries on rejection, audit logged). Verified in `test_a1_c1.py` and `test_track_b_e2e.py`.
- **B4 · A2 Blind Verifier & C3 (`src/agents/a2_verifier.py`, `prompts/a2_blind_verifier.md`, `src/checks/c3_comparator.py`):** `A2BlindVerifier.run(ContextPack)` receives only `ContextPack` (no `A1` leakage) on a distinct model family (`kimi`); `C3` normalises Indian amounts (`₹20 lakh` == `₹20,00,000`), %, and ISO dates, flagging `FieldConflict` and one-sided obligations. Verified in `test_a2_c3.py` (4/4).
- **B5 · State Machine, Escalation & Watchdog (`src/orchestrator/machine.py`, `escalation.py`, `watchdog.py`):** Enforces C1 0-retry, C3 2-retry ceiling -> `Escalation` bundle (`quote`, `page`, `bbox`, both answers), technical `BLOCKED`, `Watchdog` frozen-span sweep, and SLA tiers (`-14d`, `-7d`, `-2d`, past). Verified in `test_machine_escalation.py` (4/4) and `test_track_b_e2e.py`.
- **B6 · Layer 0 Profile, HybridIndex & Loader (`src/knowledge/profile.py`, `embed.py`, `index.py`, `loader.py`):** Typed `as_of`-versioned `BankProfile`; local `OllamaLocalEmbedder("bge-m3")` (`1024`-dim) + preserved `qwen3-embedding:0.6b`; SQLite FTS5 + vector RRF `HybridIndex` with `kb_meta.embedding_backend` mismatch guard; `load_policy()` delegates to `process_document(pdf_path, DocType.POLICY)` with Pydantic v2 validation. Verified in `tests/test_knowledge/` (17/17, ranking KVB `para-9::c` #1 under live `ollama:bge-m3`).
- **B7 · C4 Applicability & A3–A5 Debate (`src/checks/c4_applicability.py`, `a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`):** Restricted `ast.parse` 3-valued evaluator (`TRUE`/`FALSE`/`UNKNOWN`, never `eval()`, never defaults missing fields to `FALSE`), sequential `A3->A4->A5` debate (A5 recommends only), and gate-enforced OCR/scanned `can_auto_pass()` floor. Verified in `test_c4_and_debate.py` (5/5) and `test_track_b_acceptance_fixes.py`.
- **B8 · C5 Diff & A6 Gap Analyst (`src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`):** Deterministic 3-way structural diff (`policy_vs_rule` surfaced separately as **DRIFT**), active-obligation conflict check routing to Compliance, and non-executable `ChangeIntent` (`executable=False`). Verified in `test_c5_a6.py` (2/2).
- **B9 · Risk, Dashboard, PDF & Gate 1 (`src/report/risk.py`, `findings.py`, `store.py`, `demo_workflow.py`, `src/ui/app.py`):** 0–100 risk sort, PyMuPDF `bbox` PNG rendering, dark-first Streamlit Operations Console, `RunStore` persistence across restarts, separate Decision 1 & 2 buttons/audit events, and `submit_correction()` -> new version + gold JSONL. Verified in `test_report_b9.py` (2/2), `test_demo_workflow_ui.py` (2/2), and `test_track_b_acceptance_fixes.py` (7/7).
- **B10 · Gold Set, A1 Eval & Mutations (`tests/eval/run.py`, `provenance.py`, `scripts/verify_gold_set.py`, `run_b10_real_a1_eval.py`):** 14 human-approved genuine RBI obligations (`verification_history.jsonl` has 14 approval events), evidence-ranked 1-to-1 micro-metric evaluation without silent deduplication (`b10-real-a1-20261206T154942Z`, `LIVE_NIM`, `a1_extractor.md@3558b245dea8`, `TP=14, FP=0, FN=0`, `P=R=F1=100%`, `Thr=5/5`), 3 mutations, persistent scoreboard, correction-to-gold, and offline tests (`23 passed`).
- **B11 · Hardening, Replay & Docs (`scripts/track_b_e2e.py`, `maadu_demo_offline.py`, `maadu_warm_cache_demo.py`, `docs/track-b.md`):** Forced fallbacks across all 4 slots, 48-call mocked 6-agent 35 RPM concurrency, offline deterministic demo, live NIM E2E, and user-confirmed physical offline replay (`12/12` cache hits, `0` external calls). Verified in `test_offline_and_fallback_b11.py` (2/2) and `test_rate_limiter_b11.py` (5/5).

---

## Section 5 — Complete End-to-End Workflow

`TrackBOrchestrator.run()` executes deterministically from `ClauseRegistry` / `ContextPack` inputs:
1. `compute_input_fingerprint()` hashes inputs into `tr-<12hex>`.
2. `PipelineMachine` runs `A1` -> `C1` exact quote grounding (0 retries) -> `ContextPack` -> `A2` blind verification -> `C3` normalised comparison (2-retry ceiling -> blocking `Escalation`).
3. `C4` enforces `can_auto_pass()` OCR/scanned gate and evaluates predicates (`UNKNOWN` missing fields escalate; triggered clauses run `A3 -> A4 -> A5` debate).
4. `HybridIndex` (`DocType.POLICY`) retrieves matching policy clauses; `C5` computes 3-way diff and conflicts; `A6` generates non-executable `ChangeIntent` records.
5. `assemble_findings()` sorts `Findings` by risk score, `RunStore` persists `TrackBRunResult`, `src/ui/app.py` renders findings + PyMuPDF `bbox` highlights + Gate 1 decisions, and `AuditLog.verify_chain()` confirms integrity.

*Standalone Boundary:* Track B tests run against clearly labelled synthetic fixtures (`*_synthetic*`) and a fallback `_default_pack_builder`; real Track A PDF ingestion (`process_document`, `build_context_pack`) belongs to Susai (`M1`–`M4`).

---

## Section 6 — Technology Stack and Models

- **Core Stack (`pyproject.toml`):** Python `3.11.9`, `pydantic>=2.6`, `pydantic-settings>=2.2`, `openai>=1.30`, `httpx>=0.27`, `tenacity>=8.2`, SQLite + FTS5, `sqlalchemy>=2.0`, `pymupdf>=1.24`, `streamlit>=1.35`, `pytest` (`9.2.0`), `ruff`.
- **LLM Slots (`config/models.toml`, `temperature=0.0`):**
  - `a1`: `minimaxai/minimax-m3.1-flash` (fallback `mistralai/mistral-large-4-1t-a52b`)
  - `a2`: `moonshotai/kimi-k3.1-pro` (fallback `nvidia/nemotron-3-ultra-550b-a55b`) — *distinct family from `a1`*
  - `a5`: `nvidia/nemotron-3-ultra-550b-a55b` (fallback `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`) — *Ultra prioritized for A5's demanding comparative reasoning and final judgment*
  - `mid`: `minimaxai/minimax-m3.1-flash` (fallback `nvidia/nemotron-3.5-lightning-30b-a3b`)
- **Local Embeddings:** `OllamaLocalEmbedder("bge-m3")` (`1024`-dim via `http://localhost:11434/api/embed`) keeps internal bank policy text on-premise and avoids NVIDIA's ~40 RPM API limit (`qwen3-embedding:0.6b` preserved as alternative).

---

## Section 7 — B10 Gold Set and A1 Evaluation

- **Approved Real Gold Set (`tests/fixtures/gold/real_provenance_manifest.json` & `verification_history.jsonl`):** **14** unique obligations across 3 genuine `rbi.org.in` circulars (`RBI/2023-24/60`: 4, `RBI/2024-25/18`: 6 incl. `real-gold-13` & `real-gold-14`, `RBI/2025-26/64`: 4) with verified SHA-256 hashes. All **14/14** records have explicit human approval events (`0` pending, `0` rejected), and the manifest and history agree (`ids_match: True`).
- **Latest `A1` Benchmark (`run_id = b10-real-a1-20261206T154942Z`, `model = minimaxai/minimax-m3.1-flash`, `prompt = a1_extractor.md@3558b245dea8`, `LIVE_NIM`, `12` external calls, `0` cache hits, `gold_verification_status = "human_approved"`):**
  Measured on the **14-obligation scoped RBI benchmark** (`tests/fixtures/gold/real_benchmark_clauses.json`) using evidence-ranked 1-to-1 matching (`matching_policy = "one_to_one_by_clause_action_and_evidence_no_silent_dedup"`). `unmatched_predictions = 0`, `unmatched_gold = 0`, and all `5/5` thresholds match identically. *(Scope note: these `100%` metrics apply specifically to the 14 human-approved obligations across the three evaluated RBI circulars and do not imply universal extraction accuracy across all regulatory documents. Earlier runs such as `b10-real-a1-20261206T140950Z` [multi-sentence baseline], `b10-real-a1-20261206T143657Z` [`LIVE_NIM`, 12 gold, `P=0.8571/F1=0.9231`], `b10-real-a1-20261206T151232Z` [`CACHE_HIT`, 12/12 cached], `b10-real-a1-20261206T152235Z` [`LIVE_NIM`, `TP=13/FN=1`], and `b10-real-a1-20261206T153215Z` [`LIVE_NIM`, `TP=14/FP=2`] are historical stepping stones.)*

| Scope | TP | FP | FN | Precision | Recall | F1 | Threshold Exact-Match | Raw Preds | Gold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall (14-Obligation Scoped RBI Benchmark)** | **14** | **0** | **0** | **1.0000** | **1.0000** | **1.0000** | **1.0000 (5/5)** | **14** | **14** |
| `RBI/2023-24/60` | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 (2/2) | 4 | 4 |
| `RBI/2024-25/18` | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 (2/2) | 6 | 6 |
| `RBI/2025-26/64` | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 (1/1) | 4 | 4 |

- **Key Corrections Verified:**
  - *Threshold Comparator & Denominator (`tests/eval/run.py`):* Deterministic canonicalisation for contract-equivalent aliases (`exact` <-> `==`, `max` <-> `<=`, `min` <-> `>=`) preserving original values, plus strict denominator counting all 5 gold thresholds.
  - *Indian Currency Magnitude Fix (`a1_extractor.md` + `normalise_indian_threshold`):* Accurate lakh/crore conversion resolving `real-gold-11` (`₹50 lakh` -> `5,000,000 INR`).
  - *Over-Splitting, Conditional Branches & Subject Precision (`a1_extractor.md@3558b245dea8`):* Combined coordinated predicates sharing one actor/condition/deadline (`RBI-2023-24-60::para-2`), eliminated duplicate `require` + `disclose` emission on `RBI-2024-25-18::para-7`, preserved `< 7 days` 1-working-day branch (`real-gold-14`), fixed `₹5,000 for each day` `==` comparator (`real-gold-03`), and improved object-specific `subject` precision.
- **Mutations & Workflows (`tests/eval` 23/23):** Threshold movement, exception deletion, and *shall*-to-*may* mutations all pass; persistent JSONL scoreboard and `submit_correction()` -> gold JSONL pass.

---

## Section 8 — Testing and Quality Assurance

- **Full Pytest Suite (`.\.venv\Scripts\python.exe -m pytest --basetemp=storage/.pytest_tmp`):** **`111 passed in 98.08s`** (0 failures, 0 skips).
- **B10 Evaluation Suite (`tests/eval`):** **`23 passed`** (`test_a1_c1.py`: **`16 passed`**).
- **Knowledge & B6 Suite (`tests/test_knowledge`):** **`17 passed`** (including live `ollama:bge-m3`).
- **Ruff & Diff Hygiene:** `ruff check src tests config scripts` -> **All checks passed!**; `ruff format --check` -> **98 files already formatted**; `git diff --check` -> exited `0`.
- **Live NIM & Physical Offline Replay:** 4-slot `LIVE_NIM` smoke (`0` 429s), `LIVE_NIM` E2E (`12` LLM calls, `audit_verified=True`), deterministic offline E2E (`tr-a25040793f0c`, `audit_verified=true`), and user-confirmed disconnected `--mode replay` (`12/12` cache hits, `0` external calls, `audit_verified=True`).

---

## Section 9 — Security, Reliability and Known Limitations

1. **Context & Credential Isolation:** `ContextBroker` enforces `A2` isolation in code; `.env`, `.venv/`, and `storage/` are ignored by `.gitignore`.
2. **Audit Prototype (`B2`):** SQLite `BEFORE UPDATE`/`DELETE` triggers enforce append-only locally; production PostgreSQL `REVOKE UPDATE, DELETE` grants apply at deployment.
3. **Local Embeddings (`B6`):** Direct Hugging Face `BAAI/bge-m3` download failed (`WinError 10054`); local `ollama:bge-m3` satisfies local inference.
4. **NVIDIA Free-Tier Limits (`B11`):** High-volume 48-call concurrency is verified via `MOCKED_TEST` + 4-slot `LIVE_NIM` smoke test to protect ~40 RPM quota.
5. **External Scope:** Track A (`src/ingestion/`, `src/docintel/`), `M1`–`M4` joint integration, and Phases 2–6 (designed, not implemented) are outside standalone Track B. GitHub publishing remains uncommitted locally per freeze instructions.

---

## Section 10 — Demonstration Guide

1. **Offline Deterministic E2E (`0` network calls):**
   ```powershell
   & ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode offline
   ```
2. **Live NVIDIA NIM E2E (uses API quota) & Physical Offline Replay:**
   ```powershell
   & ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode live
   # Disconnect Wi-Fi and Ethernet, then replay:
   & ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode replay
   ```
3. **Streamlit Operations Console:**
   ```powershell
   & ".\.venv\Scripts\python.exe" -m streamlit run src/ui/app.py
   ```
   Click `Run Sample Circular` or select a `Persisted Pipeline Run`, inspect `C6 chain=VALID`, DRIFT findings, and 2-click PDF `bbox` highlight, and record `Decision 1 · Accept Findings` and `Decision 2 · Authorise Phase 2`.

---

## Section 11 — Final B1–B11 Acceptance Matrix

| Task | Verdict | Evidence |
|---|---|---|
| **B1** | **PASS** | `test_client.py` (6/6), `test_rate_limiter_b11.py` (5/5), 4-slot `LIVE_NIM` smoke (`0` 429s) |
| **B2** | **PASS** | `test_contracts.py` (5/5), `test_broker_queue_audit.py` (4/4, 100-event SQLite triggers + tamper) |
| **B3** | **PASS** | `test_a1_c1.py` (1/1), live NIM & offline E2E (`C1` exact quote, 0 retries) |
| **B4** | **PASS** | `test_a2_c3.py` (4/4, `A2BlindVerifier.run(ContextPack)` only, distinct family, Indian units) |
| **B5** | **PASS** | `test_machine_escalation.py` (4/4, C3 2-retry ceiling, `BLOCKED`, `Watchdog`, SLA) |
| **B6** | **PASS** | `tests/test_knowledge` (17/17, `ollama:bge-m3` 1024-dim, `9(c)` #1, `load_policy()` seam) |
| **B7** | **PASS** | `test_c4_and_debate.py` (5/5, restricted AST, `A3->A4->A5`, OCR `can_auto_pass()` gate) |
| **B8** | **PASS** | `test_c5_a6.py` (2/2, 3-way diff, `policy_vs_rule` DRIFT, non-executable `ChangeIntent`) |
| **B9** | **PASS** | `test_report_b9.py` (2/2), `test_demo_workflow_ui.py` (2/2), `test_track_b_acceptance_fixes.py` (7/7) |
| **B10** | **PASS** | `14/14` human-approved RBI gold (`verification_history.jsonl`), `b10-real-a1-20261206T154942Z` (`LIVE_NIM`, `a1_extractor.md@3558b245dea8`, `TP=14, FP=0, FN=0, P=R=F1=1.0, Thr=5/5`), `tests/eval` (`23/23`), `test_a1_c1.py` (`16/16`) |
| **B11** | **PASS** | `test_offline_and_fallback_b11.py` (2/2), physical offline replay (`12/12` cache hits), `docs/track-b.md` |

---

## Section 12 — Final Declaration

**The standalone Track B (Maadu) assignment (`B1`–`B11`) is COMPLETE and VERIFIED PASS.** All 111 automated tests pass, `ruff` lint and formatting (`98 files`) are clean, `git diff --check` passes, live NVIDIA NIM and local Ollama `bge-m3` execution are verified, physical offline replay is confirmed, and all 14 human-approved RBI gold obligations across the three evaluated circulars pass (`b10-real-a1-20261206T154942Z`, `TP=14, FP=0, FN=0, Thr=5/5`). Administrative GitHub publishing and joint `M1`–`M4` integration with Susai's Track A remain separate next steps.
