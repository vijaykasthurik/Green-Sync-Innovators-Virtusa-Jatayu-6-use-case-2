# Milestone Report — E4: Admin Issue Queue (`feat/ui-reviewer`)

## What Was Built
- `web/src/components/IssueQueue.tsx`
- Cleanly exported `IssueQueue({ issues, onAction }: IssueQueueProps)` so Vijay can import it onto the Admin Page without modification.
- Pins `critical` issues to the top with action status colour.
- Arms `Roll back` (red header glow, destructive `HoldButton` press-and-hold) when a critical issue is open. Never triggers rollback automatically.
- Shows API refusal reasons inline via `Failure`.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run lint` (`--max-warnings 0`) → exit 0
- `npm.cmd run test -- --run` → `tests/issueQueue.test.tsx` (3 tests: pins critical & arms without auto-rollback, Acknowledge calls `onAction`, completing press-and-hold on `Roll back` calls `onAction('rollback')` and renders API refusal inline)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- `PATCH /api/issues/{id}/action` **exists on `main`** (merged via PR #4 `src/api/issues.py`). Live browser verification against the local FastAPI backend is blocked by Windows Application Control blocking unsigned `.pyd` DLLs (`pymupdf._mupdf`, `_argon2_cffi_bindings._ffi`) inside `.venv`.
