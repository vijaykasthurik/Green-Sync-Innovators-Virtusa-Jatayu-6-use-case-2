# Milestone D2 Report — Issue Reporting

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (`has_open_critical` published; rollback action verified against a stand-in callable until Sudharsan's rollback endpoint lands on `main`)

## What Was Built

- `src/issues/models.py`: Typed models (`Issue`, `IssueCreate`, `IssueActionIn`, `IssueQueueOut`, `IssueSeverity`, `IssueStatus`, `IssueAction`). Every issue requires `rule_id`, `rule_version`, and `stage`.
- `src/issues/store.py`:
  - Reuses `src.api.storage.ChainedLog` directly for append-only SHA-256 hash-chained evidence (`issues_chain.jsonl`). No second chaining implementation was written.
  - Projects current issue state into SQLite matching the `issues` table schema in `ref/demo_project.md`.
  - Publishes `has_open_critical(rule_id: str, version: int) -> tuple[bool, str | None]` returning `(blocked, issue_id)`.
  - Emits C6 audit events `issue.reported` and `issue.actioned` (with actor).
  - Sets `armed: true` for open critical issues; never triggers rollback automatically.
- `src/api/issues.py`: Mounted in `src/api/app.py`.
  - `POST /api/issues`
  - `GET /api/issues?status=open` (returns `issues`, `armed`, `open_critical_count`)
  - `GET /api/issues/{issue_id}`
  - `PATCH /api/issues/{issue_id}/action` (`acknowledge`, `hold`, `roll_back` — `roll_back` delegates to the injected external rollback endpoint caller and returns HTTP 503 if unavailable, without mutating rule state itself).
- `tests/test_issues/test_issues.py`: Covers default `has_open_critical`, report arming without auto-rollback, audit event logging & chain verification, `acknowledge` clearing the gate, `roll_back` delegation & 503 when unavailable, tampering detection via `ChainedLog.verify()`, validation of required `stage` (422), 404 handling, and static guard asserting no auto-rollback trigger in `src/issues/`.

## Verification

Command run:
```powershell
.venv\Scripts\ruff.exe check src/issues src/api/issues.py tests/test_issues
.venv\Scripts\python.exe -m pytest tests/test_users tests/test_issues -q
```
Output: **38 passed** (combined D1 + D2 suites).

## Not Yet Verified (and Why)

- Live delegation to Sudharsan's rollback endpoint (`POST /api/rollout/{rule_id}/rollback`) was **not** verified because it has not landed on `origin/main`. Tested with an injected stand-in caller; returns HTTP 503 honestly when unconfigured.
- Note on `artifact.json`: did not modify `artifact.json` or `src/contracts/`.
