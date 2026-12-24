# Track B (Maadu) — Team Integration Handoff

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Team:** Green Sync Innovators  
**From:** Maadu (Track B)  
**To:** Susai (Track A) & Joint Integration Team

---

## 1. What Maadu Completed (Track B Functional Scope: 182/182 PASS)
Track B is functionally complete across **B1–B11** and verified by `77 passed` automated tests (`tests/test_knowledge`: `17 passed`), `ruff check` & `ruff format --check` (`94 files`), live Service B verification, local `local-service:embedding-model-a` retrieval, offline deterministic E2E, and physical offline warm-cache replay.

## 2. Module Ownership Boundary

### Track B Modules (Owned by Maadu)
- `config/models.toml`, `config/settings.py` (model slots & local config)
- `src/agents/` (`base.py`, `client.py`, `a1_extractor.py`, `a2_verifier.py`, `a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`, `a6_gap_analyst.py`, `prompts/*.md`)
- `src/checks/` (`c1_grounding.py`, `c3_comparator.py`, `c4_applicability.py`, `c5_diff.py`)
- `src/knowledge/` (`profile.py`, `embed.py`, `index.py`, `loader.py`)
- `src/orchestrator/` (`envelope.py`, `broker.py`, `queue.py`, `machine.py`, `escalation.py`, `watchdog.py`, `pipeline.py`)
- `src/audit/c6.py`
- `src/report/` (`risk.py`, `findings.py`, `store.py`, `demo_workflow.py`)
- `src/ui/app.py`
- `scripts/` (`maadu_check_models.py`, `maadu_demo_offline.py`, `maadu_warm_cache_demo.py`, `track_b_e2e.py`)
- `tests/eval/` (`run.py`, `test_eval_and_mutations.py`) and Track B test suites (`tests/test_*`)

### Track A Modules (Owned by Susai — Untouched by Track B)
- `src/ingestion/`
- `src/docintel/` (`api.py`, `ocr/`)
- `C2` number double-read

### Frozen Shared Contracts (Protected — No Unilateral Edits)
- `src/contracts/` (`clause.py`, `context.py`, `document.py`, `enums.py`, `envelope.py`, `errors.py`, `fragment.py`, `obligation.py`)
- `docs/INTERFACE_CONTRACT.md`

## 3. How Track B Consumes the Frozen Interface
1. **Policy Ingestion (`src/knowledge/loader.py`):**
   - `load_policy(pdf_path: str)` lazily imports `from src.docintel.api import process_document`, calls `process_document(pdf_path, DocType.POLICY)`, validates the returned `(DocumentRecord, ClauseRegistry)` against Pydantic v2 models, enforces `DocType.POLICY`, and propagates Track A errors without synthetic fallbacks.
2. **Blind Verification (`src/orchestrator/machine.py` & `src/agents/a2_verifier.py`):**
   - `PipelineMachine(..., pack_builder=...)` accepts Track A's `build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack` via `pack_builder`. Until Track A lands, `_default_pack_builder` acts as an explicit fallback.
   - `A2BlindVerifier.run(pack: ContextPack)` never receives raw `A1` outputs (`ContextBroker` enforces `ScopeViolation`).
3. **Quote Grounding (`src/checks/c1_grounding.py`):**
   - `ground()` relies on `ClauseRegistry.find_quote(quote)` returning `[(clause_id, char_offset)]`.

## 4. What Track A Must Provide
1. `src/docintel/api.py` exporting:
   - `process_document(pdf_path: str, doc_type: DocType) -> tuple[DocumentRecord, ClauseRegistry]`
   - `build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack`
2. Real `ClauseRegistry` objects with accurate `TextFragment` (`page`, `bbox`, `source=NATIVE|OCR`, `confidence`) and `find_quote()` offsets matching real PDFs.
3. `DocumentRecord` with accurate `page_count`, `ocr_page_count`, `is_scanned_doc`, and `pdf_sha256`.

## 5. How Future `M1`–`M4` Integration Should Proceed
1. **M1 (Contracts):** Review `src/contracts/` and `docs/INTERFACE_CONTRACT.md` together; merge Track A and Track B branches cleanly.
2. **M2 (API & Registries):** Wire `src.docintel.api.process_document` and pass `build_context_pack` into `PipelineMachine(..., pack_builder=build_context_pack)` and `TrackBOrchestrator(..., pack_builder=build_context_pack)`.
3. **M3 (Real PDF Grounding & Isolation):** Run `load_policy()` on real bank policy PDFs, verify `C1` exact quote grounding on real circular PDFs, and verify `A2` `ContextPack` isolation.
4. **M4 (Joint E2E):** Create `scripts/integrate.py` running PDF -> Track A -> Track B -> `Findings` / `ChangeIntent`, verify `src/ui/app.py` 2-click PDF `bbox` highlighting, and run the combined `pytest` + `ruff` suite.

## 6. Known Limitations
- **B2 Prototype DB:** Uses SQLite `BEFORE UPDATE`/`DELETE` triggers; production Postgres `REVOKE UPDATE, DELETE` grants apply at deployment.
- **B6 Local Embeddings:** Uses `local-service:embedding-model-a` (`1024`-dim) rather than Hugging Face `sentence-transformers` (`WinError 10054`).
- **B11 Live Concurrency:** 48-call 6-agent concurrency verified via `MOCKED_TEST` + 4-slot `LIVE_Service B` smoke test to protect Service B free-tier quota.
- **Phases 2–6:** Designed in `docs/Architecture_v4.pdf`, not implemented.
- **Git State:** Uncommitted/unpushed locally per freeze instructions.
