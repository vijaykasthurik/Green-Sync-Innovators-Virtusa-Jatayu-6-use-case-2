# Milestone Report — E2: Issue Report Flow (`feat/ui-reviewer`)

## What Was Built
- `web/src/scenes/issues/IssueReportForm.tsx`, `types.ts`, `index.ts`
- Prefills read-only, non-editable rule id, rule version, and rollout stage.
- Required `What happened` textarea and four-option severity radio group with one-line explanations.
- Selecting `critical` switches the submit control to Vijay's `HoldButton` (700ms press-and-hold, `Space` keyboard support).
- Shows a persistent confirmation card with the `issue_id` on success, and renders the API's own error message on failure.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run lint` (`--max-warnings 0`) → exit 0
- `npm.cmd run test -- --run` → `tests/issueReportForm.test.tsx` (4 tests: read-only prefill & explanations, persistent issue id, completing press-and-hold via keyboard `Space`, API failure reason verbatim)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- `POST /api/issues` **exists on `main`** (merged via PR #4 `src/api/issues.py`). Live browser verification against the local FastAPI backend is blocked by Windows Application Control blocking unsigned `.pyd` DLLs (`pymupdf._mupdf`, `_argon2_cffi_bindings._ffi`) inside `.venv`.
