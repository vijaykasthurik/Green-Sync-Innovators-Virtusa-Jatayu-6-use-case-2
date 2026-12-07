# Track B (Maadu) — Freeze & Integration Handoff

## A. Project Identity
- **Project:** Virtusa Jatayu Season 6 — Use Case 2 (Regulatory Circular to Live Rule Engine)
- **Team:** Green Sync Innovators
- **Track B Ownership (Maadu):** Layers 0, 3, 4, 5, 6, Orchestrator, C6 Audit, Evaluation, and Operations Dashboard (`src/knowledge/`, `src/agents/`, `src/checks/`, `src/orchestrator/`, `src/audit/`, `src/report/`, `src/ui/`)
- **Project Location:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`

---

## B. Completion Matrix (B1–B11)

| Milestone | Implemented Functionality | Source Files | Test Files | Status |
|---|---|---|---|---|
| **B1 · Model client, cache, NIM key** | `LLMClient`, `ModelConfig`, `load_model_configs()`, `model_family()`, SHA-256 disk cache, 3x tenacity retries, fallback switching, ~35 RPM limiter | `src/agents/base.py`, `src/agents/client.py`, `config/models.toml`, `scripts/maadu_check_models.py` | `tests/test_agents/test_client.py` (6/6) | **PASS** |
| **B2 · Envelope, broker, queue, C6** | `Envelope`/`Response` re-export, `ContextBroker` (`ScopeViolation` on A2 isolation), `SpanQueue` idempotency replay, `AuditLog` SHA-256 chain + SQLite triggers | `src/orchestrator/envelope.py`, `src/orchestrator/broker.py`, `src/orchestrator/queue.py`, `src/audit/c6.py` | `tests/test_orchestrator/test_broker_queue_audit.py` (4/4) | **PASS** |
| **B3 · A1 Extractor & C1 Grounding** | `A1Extractor` + index-mapped prompt; `C1` exact quote grounding via `ClauseRegistry.find_quote()` with 0 retries and audit logging | `src/agents/a1_extractor.py`, `src/agents/prompts/a1_extractor.md`, `src/checks/c1_grounding.py` | `tests/test_agents/test_a1_c1.py` (1/1) | **PASS** |
| **B4 · A2 Blind Verifier & C3** | `A2BlindVerifier.run(ContextPack)` (structurally isolated from A1), independent prompt, `C3` Indian unit normalisation & field diff | `src/agents/a2_verifier.py`, `src/agents/prompts/a2_blind_verifier.md`, `src/checks/c3_comparator.py` | `tests/test_agents/test_a2_c3.py` (4/4) | **PASS** |
| **B5 · Machine, escalation, watchdog** | `PipelineMachine` (C1 0-retry, C3 2-retry ceiling -> `Escalation` with `quote`, `page`, `bbox`, both answers), `Watchdog`, SLA tiers | `src/orchestrator/machine.py`, `src/orchestrator/escalation.py`, `src/orchestrator/watchdog.py` | `tests/test_orchestrator/test_machine_escalation.py` (4/4) | **PASS** |
| **B6 · Layer 0 profile & HybridIndex** | `BankProfile` (`as_of` replay + synthetic KVB profile), `OllamaLocalEmbedder("bge-m3")` & `qwen3-embedding:0.6b`, SQLite FTS5+vector `HybridIndex` (RRF + `kb_meta` backend guard), `load_policy()` seam | `src/knowledge/profile.py`, `src/knowledge/embed.py`, `src/knowledge/index.py`, `src/knowledge/loader.py` | `tests/test_knowledge/test_knowledge.py` (4/4), `tests/test_knowledge/test_embedders.py` (4/4) | **PASS** |
| **B7 · C4 Applicability & A3–A5 Debate** | Restricted `ast.parse` 3-valued evaluator (`TRUE`/`FALSE`/`UNKNOWN`), OCR `can_auto_pass()` floor, sequential `A3 -> A4 -> A5` debate via `ContextBroker` | `src/checks/c4_applicability.py`, `src/agents/a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`, `src/agents/prompts/a3–a5.md` | `tests/test_checks/test_c4_and_debate.py` (5/5) | **PASS** |
| **B8 · C5 Diff & A6 Gap Analyst** | `C5` deterministic 3-way diff (`policy_vs_rule` reported separately as **DRIFT**), conflict routing to Compliance, non-executable `ChangeIntent` | `src/checks/c5_diff.py`, `src/agents/a6_gap_analyst.py`, `src/agents/prompts/a6_gap_analyst.md` | `tests/test_checks/test_c5_a6.py` (2/2) | **PASS** |
| **B9 · Risk, Dashboard, PDF, Gate 1** | Risk scoring (`0–100`), `Findings` assembly, PyMuPDF `bbox` PNG highlighting, separate Gate 1 Decision 1 & 2 audit events, correction -> new version + gold JSONL, Streamlit console + `Run Sample Circular` | `src/report/risk.py`, `src/report/findings.py`, `src/report/demo_workflow.py`, `src/ui/app.py` | `tests/test_report/test_report_b9.py` (2/2), `tests/test_report/test_demo_workflow_ui.py` (2/2) | **PASS** |
| **B10 · Gold Set & Mutation Tests** | 12-case `obligations.jsonl` gold set, `score_extraction()` (precision/recall/F1/threshold exact match), scoreboard, mutation suite | `tests/eval/run.py`, `tests/fixtures/gold/obligations.jsonl` | `tests/eval/test_eval_and_mutations.py` (4/4) | **PASS** |
| **B11 · Hardening, Limiter, Offline Demo** | Physical offline demo, real-LLM warm-cache warmup + offline replay, 4-slot fallbacks, 35 RPM sliding-window `_ACCOUNT_LIMITER`, `docs/track-b.md` | `scripts/maadu_demo_offline.py`, `scripts/maadu_warm_cache_demo.py`, `docs/track-b.md` | `tests/test_orchestrator/test_offline_and_fallback_b11.py` (2/2), `tests/test_agents/test_rate_limiter_b11.py` (5/5) | **PASS (free-tier scope noted)** |

*(Shared contracts in `src/contracts/` and `tests/test_contracts/test_contracts.py` (5/5) + `tests/test_setup.py` (2/2) also pass.)*

---

## C. Technical Architecture
- **Six AI Agents:** `A1 · Extractor` (`a1`), `A2 · Blind Verifier` (`a2`, isolated `ContextPack` only), `A3 · Advocate` (`mid`), `A4 · Challenger` (`mid`), `A5 · Adjudicator` (`a5`, recommendation only), `A6 · Gap Analyst` (`mid`, explains C5 diffs).
- **NVIDIA NIM Model Roster (`config/models.toml`):**
  - `a1`: `minimaxai/minimax-m3.1-flash` (fallback `mistralai/mistral-large-4-1t-a52b`)
  - `a2`: `moonshotai/kimi-k3.1-pro` (fallback `nvidia/nemotron-3-ultra-550b-a55b`) — distinct family from `a1`
  - `a5`: `nvidia/nemotron-3-ultra-550b-a55b` (fallback `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`)
  - `mid`: `minimaxai/minimax-m3.1-flash` (fallback `nvidia/nemotron-3.5-lightning-30b-a3b`)
- **Local Embedding Backends:**
  - Primary local backend: `OllamaLocalEmbedder("bge-m3")` (`ollama:bge-m3`, `1024`-dim via `http://localhost:11434/api/embed`).
  - Preserved local alternative: `OllamaLocalEmbedder("qwen3-embedding:0.6b")` (`ollama:qwen3-embedding:0.6b`, `1024`-dim).
  - `HybridIndex` stores `kb_meta.embedding_backend` in SQLite and blocks mixing vectors across models unless `rebuild=True` is explicitly passed.
- **Deterministic Checks & Orchestration:** `C1` exact quote grounding (0 retries), `C3` normalised comparator (2-retry ceiling), `C4` restricted `ast.parse` 3-valued evaluator (no `eval()`, `UNKNOWN` on missing fields, OCR confidence floor), `C5` 3-way structural diff (`policy_vs_rule` DRIFT), `ContextBroker` scope enforcement, `SpanQueue` idempotency, `Watchdog`, and `C6 AuditLog` (SHA-256 `prev_event_hash` chain + SQLite append-only triggers).
- **UI (`src/ui/app.py`):** Dark-first Streamlit Operations Console with Live Run Console, Findings Dashboard, separate DRIFT section, PyMuPDF `bbox` PDF highlighting, and separate Gate 1 Decision 1 & Decision 2 controls.

---

## D. Validation Evidence (Distinguished by Execution Mode)
- **Full Automated Suite (`pytest`):** `56 passed in 64.64s` (offline suite `55 passed, 1 deselected`; `live_ollama` suite `8 passed` in `tests/test_knowledge/`).
- **Ruff Lint & Format:** `ruff check src tests config scripts` -> `All checks passed!`; `ruff format --check src tests config scripts` -> `88 files already formatted`.
- **Live External NVIDIA NIM Tests:**
  - 4-slot live smoke test (`a1`, `a2`, `a5`, `mid`) via `_ACCOUNT_LIMITER`: `4` requests, `0` HTTP `429`s.
  - Real-LLM warm-cache warmup (`scripts/maadu_warm_cache_demo.py --mode warmup`): `6` calls (`5` external NIM calls, `1` cache hit), `grounded_obligations=2`, `findings=1`, `has_drift=True`, `audit_verified=True`.
- **Local Ollama Tests (`localhost:11434`):**
  - `ollama:bge-m3` live `HybridIndex` persistence/reload + synthetic KVB search (`"collateral free loan limit"`): `SYNTHETIC-KVB-MSME-2026::para-9::c` ranked `#1` (`score=0.032787`).
  - `ollama:qwen3-embedding:0.6b` verified at `1024`-dim repeatable vectors and `#1` retrieval.
- **Synthetic Deterministic & Offline Tests:**
  - Physical laptop offline demo (Wi-Fi & Ethernet disconnected): CLI (`scripts/maadu_demo_offline.py` -> `{'findings': 1, 'has_drift': True, 'risk_score': 80, 'audit_verified': True}`) + Streamlit `Run Sample Circular` + PDF highlight + Gate 1 verified in browser.
  - Warm-cache offline replay (`scripts/maadu_warm_cache_demo.py --mode replay` in no-network sandbox): `6/6` cache hits, `0` external calls, `audit_verified=True`.
- **Mocked Concurrency & Limiter Tests:**
  - 40 concurrent mocked requests across 4 slots + 48 concurrent mocked 6-agent pipeline calls (`test_rate_limiter_b11.py` 5/5): rolling 60s peak `<= 35`, `429`/timeout/fallback paths consume limiter capacity, cache hits consume `0` tokens.

---

## E. Security & Repository State
- `.env`, `.venv/`, `storage/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, and `*.egg-info/` are excluded by `.gitignore` (`git check-ignore -v .env` -> `.gitignore:4:.env`).
- Independent security scans (`src/`, `tests/`, `scripts/`, `docs/`, `config/`) confirmed: `0` AST `eval()` calls, `0` `needs_human` references in `src/agents/`, and `0` real credentials.
- Current branch is `main` with **no initial commit**; GitHub `origin` has **no published branches or tags**; **no files have been staged, committed, or pushed**.

---

## F. Track A Integration Boundary (`M1`–`M4` Pending)
- **Milestones M1–M4 remain PENDING.**
- Track B consumes Track A solely through `INTERFACE_CONTRACT.md` (untouched) and the two `src/docintel/api.py` functions:
  - `process_document(pdf_path: str, doc_type: DocType) -> tuple[DocumentRecord, ClauseRegistry]`
  - `build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack`
- Until Track A (`src/ingestion/`, `src/docintel/`, and real `tests/fixtures/registries/*.registry.json` + `tests/fixtures/pdfs/*.pdf`) lands, Track B operates independently against its clearly labelled synthetic fixtures.

---

## G. Known Limitations
1. Direct `sentence-transformers` download of `BAAI/bge-m3` from `huggingface.co` / `hf-mirror.com` is blocked on this network (`WinError 10054`); local `ollama:bge-m3` (`1024`-dim) is the verified BGE-M3 backend.
2. Independent Track B tests use clearly labelled synthetic RBI/KVB fixtures (`*_synthetic.registry.json` and `rbi_prepayment_charges_synthetic.pdf`).
3. Full live 6-agent NVIDIA NIM stress testing was omitted to protect NVIDIA's free-tier account quota (~40 RPM).
4. **Phases 2–6** (rule DSL authoring, 12-month backtest, Gate 2, shadow mode, 5/25/100 rollout ramp, rollback) are **designed in `Architecture_v4.pdf` and not implemented**.

---

## H. Future Joint Integration Checklist
- [ ] Verify Track A (`src/ingestion/`, `src/docintel/api.py`) implements `process_document()` and `build_context_pack()` per `INTERFACE_CONTRACT.md`.
- [ ] Verify Pydantic v2 contract compatibility across `src/contracts/` (M1 PR review & merge).
- [ ] Connect real `ClauseRegistry` and `ContextPack` outputs from Track A (M2).
- [ ] Test `C1` exact quote grounding and `offsets` round-trip on real Track A PDFs (M3).
- [ ] Verify `A2` blind-verification isolation (`test_isolation.py`) against real `ContextPack`s.
- [ ] Run `scripts/integrate.py` end-to-end from PDF to `ChangeIntent` (M4).
- [ ] Run the combined Track A + Track B `pytest` suite and `ruff` checks.
- [ ] Verify `C6` audit chain integrity and two-click PDF `bbox` highlighting in `src/ui/app.py`.
- [ ] Perform joint acceptance testing and warm-cache offline rehearsal.
