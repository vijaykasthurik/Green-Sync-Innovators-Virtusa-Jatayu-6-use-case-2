# Denipal — Repository Inventory

Read-only inventory before implementing Milestones D1–D5 on branch `feat/doc-and-users`.

## Files Inspected

| File | What Exists & How We Reuse It |
|---|---|
| `src/api/auth.py` | Staff auth with `PasswordFileProvider` (argon2), server-side SQLite sessions, CSRF cookie/header. Roles: `analyst` (1), `approver` (2), `admin` (3). Separate from demo borrowers. |
| `src/api/users.py` | Staff login store (CLI `add` / `list`). Not merged with demo borrower accounts in `src/users/`. |
| `src/api/decisions.py` | Calls `src.report.findings.record_decision_2` and appends to `readmodels.decisions_log()` (which is a `ChainedLog`). |
| `src/api/storage.py` | Defines **`ChainedLog`** — append-only SHA-256 hash-chained JSONL with `prev_hash`, `hash`, `append()`, `iter_raw()`, and `verify() -> (bool, int \| None)`. Reused directly by `src/issues/`. |
| `src/audit/c6.py` | SQLite `AuditLog` with `BEFORE UPDATE` and `BEFORE DELETE` triggers raising `ABORT`, plus `verify_chain() -> bool`. |
| `src/api/sanitize.py` | Strips internal engine/provider/library names and secrets from browser-facing payloads (`clean_text`, `clean_obj`, `forbidden_terms`). Reused where user-facing responses carry free text. |
| `src/api/vocab.py` | Plain-language labels and tooltips for API statuses. |
| `src/api/app.py` | FastAPI app factory mounting `studio.router` inline and serving `web/dist` SPA fallback. New routers (`users_demo.router`, `issues.router`) mount right beside `studio.router`. |
| `src/docintel/ocr/cascade.py` | Two-engine cascade (`ocria-nano` → `rapidocr` default; `OCR_BACKEND=rapidocr` override). `quality_gate()` checks confidence, identifier sanity, cell grid, sequence, and junk ratio. `should_run_fallback()` skips fallback on confidence-only failures. `select_best_ocr_attempt_with_reason()` ranks primary vs fallback when both fail. |
| `src/docintel/ocr/ocria.py` | Optional `liteparse` `ocria-nano@1.5.0` adapter with SHA-256 manifest verification and explicit `OcriaAvailability`. |
| `src/docintel/tables.py` | Native PyMuPDF table cleaner (`ExtractedTable`, `clean_pymupdf_table`, `merge_cross_page_tables`, `extract_clean_tables`) plus `_clean_ocr_table`. Does not yet gate OCR grids on DPI or corroborate column count across two independent methods. |
| `src/ingestion/relation.py` | Document-level relation resolver (`resolve()`) returning `(RelationKind, matched_ids)` for `NEW`, `AMENDED`, `SUPERSEDING`, or `UNKNOWN`. Extracts circular numbers, dept refs, and named directions. Reused and extended outward by `src/knowledge/closure.py`. |
| `src/ingestion/validate.py` | PDF intake gates: `%PDF` magic bytes, minimum byte length, logged Content-Type, SHA-256 helper. |
| `src/knowledge/loader.py` | Loads bank policy PDFs via `src.docintel.api.process_document`, loads active obligations (Amendment 1 T3/T4), and extracts normalised forms. Left untouched (owned by Akash S M). |
| `src/docintel/vocabularies/indian_states.py` | 28 Indian States and 8 UTs normalised via `normalise_vocab_token()`. |

## Milestone 0a Status Check

- `origin/main` does **not** yet have `docs/contracts/MILESTONE_0A.md`.
- `origin/feat/rule-core` **does** have `docs/contracts/MILESTONE_0A.md` (commits `4af8196` through `4329dc5`), including `src/contracts/rule.py`, `src/store/rules.py`, and `src/api/rules.py`.
- Because `feat/doc-and-users` branches from `main`, D1 and D2 use clean typed stand-ins for Sudharsan's decision engine and rollback endpoint, and record that clearly in their reports.

## Key Constraints Noted

- Never edit `src/contracts/`, `config/models.toml`, `src/agents/prompts/`, or `evaluation/held_out/`.
- Never add keys to `artifact.json`.
- Never enable PaddleOCR.
- Keep `src/api/users.py` (staff logins) strictly separate from `src/users/` (five demo borrowers).
- Reuse `src.api.storage.ChainedLog` for issue event chaining; do not write a second chaining implementation.
