# Track B (Maadu) — Architecture, Model Selection & Technical Reference

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Team:** Green Sync Innovators  
**Track Owner:** Maadu — Track B  

---

## 1. Project Overview
The *Regulatory Circular to Live Rule Engine* automates regulatory compliance analysis for banking operations: ingesting RBI circulars, extracting verifiable obligations, checking bank-specific applicability, comparing circular obligations against internal bank policy and active rules, detecting policy-vs-rule drift, and presenting risk-scored findings with PDF evidence to human Compliance reviewers under an immutable audit trail.

## 2. Track B Scope
Maadu owns **Track B**:
- **Layer 0 (`src/knowledge/`):** `BankProfile`, local embeddings, `HybridIndex`, and `load_policy()` consumer.
- **Layer 3 (`src/agents/a1_extractor.py`, `a2_verifier.py`, `src/checks/c1_grounding.py`, `c3_comparator.py`):** Structured extraction, exact quote grounding, blind verification, and normalised comparison.
- **Layer 4 (`src/checks/c4_applicability.py`, `src/agents/a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`):** Three-valued applicability AST evaluation, OCR/scanned confidence gate, and conditional debate.
- **Layer 5 (`src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`):** Deterministic 3-way structural diff, DRIFT separation, conflict check, and non-executable `ChangeIntent`.
- **Layer 6 (`src/report/*`, `src/ui/app.py`):** Risk scoring, `Findings`, PyMuPDF `bbox` PDF highlighting, `RunStore`, Gate 1 Decision 1 & 2, and correction routing.
- **Orchestration & Audit (`src/orchestrator/*`, `src/audit/c6.py`, `src/agents/base.py`, `client.py`, `tests/eval/`):** `Envelope`, `ContextBroker`, `SpanQueue`, `PipelineMachine`, `Escalation`, `Watchdog`, `TrackBOrchestrator`, `C6 AuditLog`, 35 RPM limiter, SHA-256 disk cache, and gold-set/mutation evaluation.

## 3. Architecture and Components
- **Six Agents (`A1`–`A6`):**
  - `A1 · Extractor`: extracts one obligation per requirement with `clause_index` and verbatim `quote`.
  - `A2 · Blind Verifier`: receives only `ContextPack` (`A2BlindVerifier.run(pack)`); structurally isolated from `A1`.
  - `A3 · Advocate`, `A4 · Challenger`, `A5 · Adjudicator`: sequential debate on triggered clauses; `A5` issues a recommendation only.
  - `A6 · Gap Analyst`: explains deterministic `C5` diffs and emits non-executable `ChangeIntent` (`executable: Literal[False] = False`).
- **Deterministic Code Checks (`C1`, `C3`, `C4`, `C5`):**
  - `C1`: exact `ClauseRegistry.find_quote()` grounding (whitespace normalisation only, 0 fuzzy match, 0 retries).
  - `C3`: Indian currency/grouping, %, and ISO date normalisation + conflict/one-sided diffing (2-retry ceiling).
  - `C4`: restricted `ast.parse` 3-valued evaluator (`TRUE`/`FALSE`/`UNKNOWN`, never `eval()`) + OCR/scanned gate.
  - `C5`: 3-way structural diff (`circular_vs_policy`, `circular_vs_rule`, `policy_vs_rule` DRIFT) + active conflict detection.
  - *(Note: `C2` number double-read belongs to Susai's Track A, not Track B.)*
- **C6 Audit (`src/audit/c6.py`):** SHA-256 hash-chained `AuditLog` with SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers (`trg_audit_no_update`, `trg_audit_no_delete`).
- **Context Broker & Orchestrator (`src/orchestrator/*`):** `ContextBroker` enforces `context_scope` in Python (`ScopeViolation` on `A2` accessing `A1` or raw clauses); `SpanQueue` provides idempotency-key replay; `PipelineMachine`, `Escalation`, `Watchdog`, and `TrackBOrchestrator` coordinate execution and halt on unresolved blocking escalations.
- **BankProfile & HybridIndex (`src/knowledge/*`):** `BankProfile` supports typed `as_of` historical replay; `HybridIndex` combines SQLite FTS5 keyword search and cosine vector similarity via Reciprocal Rank Fusion (`RRF`), with `kb_meta.embedding_backend` mismatch protection.
- **Reporting & Dashboard (`src/report/*`, `src/ui/app.py`):** Risk scoring (`0–100`), `RunStore` persistence, PyMuPDF `bbox` PNG highlighting, dark-first Streamlit Operations Console, separate Gate 1 Decision 1 & 2 buttons, and gold-set correction routing.

## 4. Technology Stack
Per `pyproject.toml` and the verified local `.venv` environment:
- **Runtime:** Python `3.11.9` (`requires-python = ">=3.11,<3.12"`)
- **Schemas & Config:** `pydantic>=2.6`, `pydantic-settings>=2.2`, `python-dotenv>=1.0`, `tomllib`
- **LLM & HTTP Clients:** `openai>=1.30`, `httpx>=0.27`, `tenacity>=8.2`
- **Storage & Search:** SQLite (`sqlite3` + FTS5 + vector cosine RRF), `sqlalchemy>=2.0`
- **Embeddings:** Local Ollama `bge-m3` (`1024`-dim via `http://localhost:11434/api/embed`); `sentence-transformers>=3.0` supported in code
- **PDF Rendering & UI:** `pymupdf>=1.24`, `streamlit>=1.35`
- **Quality & Testing:** `pytest>=8.0` (`9.2.0` installed), `pytest-asyncio>=0.23`, `ruff>=0.5`

## 5. AI Model Selection and Rationale
All slots in `config/models.toml` use `temperature = 0.0` for deterministic structured extraction and adjudication:

| Slot | Primary Model ID | Fallback Model ID | Family | Why Selected |
|---|---|---|---|---|
| `a1` | `minimaxai/minimax-m3.1-flash` | `mistralai/mistral-large-4-1t-a52b` | MiniMax | Fast, accurate structured JSON obligation extraction |
| `a2` | `moonshotai/kimi-k3.1-pro` | `nvidia/nemotron-3-ultra-550b-a55b` | Kimi | Distinct model family from `a1` so blind verification avoids correlated blind spots |
| `a5` | `nvidia/nemotron-3-ultra-550b-a55b` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | Nemotron | Highest-capacity reasoning model prioritized because A5 performs the system's most demanding comparative reasoning and final judgment; Nano Omni reserved for operational fallback |
| `mid` | `minimaxai/minimax-m3.1-flash` | `nvidia/nemotron-3.5-lightning-30b-a3b` | MiniMax | Shared lightweight slot for `A3`, `A4`, and `A6` |
| `embed` | `BAAI/bge-m3` (`ollama:bge-m3` verified; `ollama:qwen3-embedding:0.6b` alt) | — | Local | Policy text stays on-premise and avoids NVIDIA's ~40 RPM API bottleneck |

`HybridIndex` uses `ollama:bge-m3` (`1024`-dim) identically for both document chunks and search queries, preventing vector mixing across backends.

## 6. Workflow
From `ClauseRegistry` and `ContextPack` inputs (`TrackBOrchestrator.run()` in `src/orchestrator/pipeline.py`):
1. `compute_input_fingerprint()` (`tr-<12hex>`) hashes inputs for deterministic replay.
2. **Layer 3 (Independent Fan-Out):** `PipelineMachine.run_layer3()` builds positional `ContextPack` batches (`build_packs_for_run()` / `_default_pack_builder()`) from `registry.clauses` **before** `A1` runs, then fans out to both `A1` (raw clauses) and `A2` (`ContextPack`, isolated by `ContextBroker`) over identical clause batches. `C1` (`ground()`) runs on **both** `A1` and `A2` outputs with 0 retries (rejections logged with agent name). `C3` (`compare()`) compares both grounded sets (2-retry ceiling -> human escalation).
3. **Verified Obligation Registry (`src/orchestrator/registry.py`):** Promoted obligations enter `VerifiedObligationRegistry` carrying `version`, `verification.method` (`"maker_checker"`), `verification.agreed_on` (`"first_pass"` | `"after_retry_1"` | `"after_retry_2"` | `"human_resolved"`), `verification.resolved_by`, and both agents' `C1` grounding results. Human corrections via `submit_correction()` append `version + 1` while preserving prior versions.
4. **Layer 4 (Applicability & Debate):** Deterministic predicate builder **`build_predicate(ob)`** (`src/checks/c4_applicability.py`) translates `subject`/`condition` into a restricted-AST `Predicate`. `C4` (`evaluate()`) returns `TRUE`/`FALSE`/`UNKNOWN`: `UNKNOWN` with missing fields escalates; `FALSE` routes to Compliance sign-off and `Findings` (never dropped, zero `ChangeIntent`s); OCR/scanned provenance sets `requires_human_verification()` (`can_auto_pass() == False`) without flipping applicability. Triggered clauses run `A3 -> A4 -> A5` debate.
5. **Layer 5 (Conflict-First Ordering & Diff):** `HybridIndex` (`DocType.POLICY`) retrieves matching policy clauses -> **`check_conflicts()` runs BEFORE the diff** (conflicting obligations exit to Compliance with a conflict finding and **zero** `ChangeIntent`s) -> `obligation_to_normalised()` -> `C5` (`diff_forms()`) 3-way structural diff (`policy_vs_rule` surfaced separately as **DRIFT**) -> `A6` explanation & non-executable `ChangeIntent`.
6. **Layer 6 & Audit:** Risk-sorted `Findings` + `RunStore` persistence + `C6 AuditLog.verify_chain()`.

### Maker-Checker Before vs. After Layer 3 Flow Fix
*(Before Fix 1 & Fix 2, `A2` only received `clause_id`s grounded by `A1` and `C1` did not ground `A2` quotes, masking missed clauses and inflating agreement. Post-fix live deltas will be populated by the measurement run.)*

| Metric | Before Flow Fix (Narrowed A2, Unchecked A2 Quotes) | After Flow Fix (Independent Full-Set A2, C1 on Both) |
|---|---|---|
| `agreement_rate` | `1.0` (artefact on narrowed input) | *Pending `RUN_TrackB_test` measurement* |
| `only_in_a1` count | `0` | *Pending `RUN_TrackB_test` measurement* |
| `only_in_a2` count | `0` (blind to A1 omissions) | *Pending `RUN_TrackB_test` measurement* |
| `retries_used` | `0` | *Pending `RUN_TrackB_test` measurement* |
| `escalations` | `0` | *Pending `RUN_TrackB_test` measurement* |

## 7. Testing and Verification
- **Full Pytest Suite (Automated + Live Ollama):** `111 passed in 98.08s` (`.\.venv\Scripts\python.exe -m pytest --basetemp=storage/.pytest_tmp`, 0 failures, 0 skips).
- **B10 Real Gold & A1 Evaluation (`tests/eval`):** `23 passed` (`tests/test_agents/test_a1_c1.py`: `16 passed`); latest fresh `LIVE_NIM` `A1Extractor` evaluation (`b10-real-a1-20261206T154942Z`, `minimaxai/minimax-m3.1-flash`, `a1_extractor.md@3558b245dea8`, `12` external calls, `0` cache hits) against `14/14` human-approved RBI gold records across the 3 evaluated circulars: `TP=14, FP=0, FN=0`, `P=1.0000`, `R=1.0000`, `F1=1.0000`, `threshold_exact_match=5/5 (1.0000)`. *(Scoped to the 14 human-approved obligations across the 3 evaluated RBI circulars; earlier runs such as `b10-real-a1-20261206T140950Z` and `b10-real-a1-20261206T143657Z` are superseded historical baselines.)*
- **Knowledge & B6 Suite (`tests/test_knowledge`):** `17 passed in 24.03s` (includes live `ollama:bge-m3` retrieval, `BankProfile` `as_of` replay, `HybridIndex` reload/mismatch guard, `load_policy()` Tests A–G via contract test double, and `B6 -> C5 -> ChangeIntent` integration).
- **Ruff Lint & Format:** `ruff check src tests config scripts` -> `All checks passed!`; `ruff format --check src tests config scripts` -> `98 files already formatted`.
- **Live NVIDIA NIM (`LIVE_NIM`):** 4-slot live smoke test (`4` requests, `0` HTTP `429`s) and live E2E run (`12` LLM calls: `3` external + `9` cache hits on recorded run, `2` DRIFT findings, `audit_verified=True`).
- **Physical Offline Replay (`USER_CONFIRMED_PHYSICAL_OFFLINE`, `CACHE_HIT`):** Network-disconnected `--mode replay` achieved `12/12` cache hits, `0` external calls, identical findings, and `audit_verified=True`.
- **Dashboard & Audit (`DETERMINISTIC_TEST`, `SYNTHETIC_FIXTURE`):** Streamlit `AppTest` + `RunStore` restart persistence + separate Gate 1 Decision 1 & 2 C6 events + 100-event SQLite tamper detection all verified.
- *(Note: Concurrency of 48 6-agent calls under the 35 RPM limiter is verified via `MOCKED_TEST` with virtual clock rather than a 48-call live NIM stress test.)*

## 8. Known Weaknesses and Limitations
1. **Track A PDF Processing Pending (`src/docintel/api.py` Absent):** `src/docintel/api.py` does not exist in this repo yet. Track B currently runs with two documented fallback call points:
   - `load_policy()` (`src/knowledge/loader.py`) expects `src.docintel.api.process_document(pdf_path, DocType.POLICY)` and raises `DocIntelError("layer2_unavailable")` when absent; standalone runs load pre-built `ClauseRegistry` JSON fixtures instead.
   - `PipelineMachine` (`src/orchestrator/machine.py`) falls back from Track A's `build_context_pack(registry, clause_ids)` to `_default_pack_builder(registry, clause_ids)` (empty `neighbour_clauses` and `defined_terms`). When `src.docintel.api` lands, both call points switch to Track A's real outputs without changing orchestrator logic, and `ContextPack` will populate real neighbouring clauses and defined terms while A2 stays blind to document identity (`E1`).
2. **SQLite Prototype vs Production PostgreSQL (`B2`):** Local SQLite enforces append-only via `BEFORE UPDATE`/`BEFORE DELETE` triggers; production PostgreSQL `REVOKE UPDATE, DELETE` role grants apply at deployment.
3. **NVIDIA Free-Tier NIM (Evaluation Only):** ~40 RPM account-wide ceiling is guarded by a 35 RPM `AccountRateLimiter`; high-volume concurrency was tested via `MOCKED_TEST`.
4. **Hugging Face Direct Download (`B6`):** Direct `sentence-transformers` download of `BAAI/bge-m3` failed (`WinError 10054`); local `ollama:bge-m3` is the verified BGE-M3 backend.
5. **Phases 2–6 Designed, Not Implemented:** Rule authoring DSL, 12-month backtest, Gate 2, shadow mode, 5/25/100 rollout ramp, and rollback are designed in `docs/Architecture_v4.pdf` and out of Phase 1 scope.

## 9. Security and Operational Considerations
- **API Keys & Secrets:** `NVIDIA_API_KEY` is loaded from `.env` via `pydantic-settings`; `.env`, `.venv/`, and `storage/` are ignored by `.gitignore` and never printed or committed.
- **Local Embeddings:** `ollama:bge-m3` runs on `http://localhost:11434`, keeping internal bank policy text local.
- **Rate Limiting & Cache:** Single module-level `AccountRateLimiter(rpm=35.0, burst=5.0)` governs all 6 agents; `LLM_CACHE=1` stores SHA-256 cached completions in `storage/llm_cache/` for deterministic offline replay.
- **Audit & OCR Gates:** `C6` hash-chain + SQLite triggers detect tampering; `can_auto_pass()` enforces mandatory human review in gate code for any OCR clause or scanned document (`is_scanned_doc=True`).

## 10. Current Completion Status
- **Track B (`B1`–`B11`):** **PASS** (standalone Track B complete: `111/111` pytest, `14/14` human-approved RBI gold records, `b10-real-a1-20261206T154942Z` `TP=14, FP=0, FN=0, P=R=F1=1.0, Thr=5/5` on the 3 evaluated circulars & offline-reproducible).
- **Integration (`M1`–`M4`):** **PENDING** joint integration with Susai's Track A.
- **GitHub Branch / PR Status:** Intentionally uncommitted/unpushed locally (`main` unborn, 0 commits, 0 `track-b/*` branches, 0 PRs) per freeze instructions.
- **Phases 2–6:** Designed in `docs/Architecture_v4.pdf`, **not implemented**.
