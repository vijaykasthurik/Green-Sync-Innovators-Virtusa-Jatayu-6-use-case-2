# A2A Agent Card & JSON-RPC Endpoint Report

> Sections 1-7 record the first implementation. The Fixes section at the end supersedes them. Current state: 12 tests passing, full event history, analyst role enforced on mutating methods, and A2A runs written to the hash-chained actions log.

**Branch:** `feat/a2a`  
**Repository:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`

## 1. What the Live A2A Spec Says (`https://a2a-protocol.org/`)
- **Well-known discovery path:** `GET /.well-known/agent-card.json` (unauthenticated, JSON).
- **Current `protocolVersion`:** `"1.0"` (nested inside `supportedInterfaces[]` rather than root-level in v1.0).
  - *Difference from prompt:* Earlier A2A v0.3 drafts placed `protocolVersion`, `url`, and `preferredTransport` at root level; A2A v1.0 §4.4.1 moved them into `supportedInterfaces: [{ url, protocolBinding: "JSONRPC", protocolVersion: "1.0" }]`.
  - We followed the published A2A v1.0 Agent Card shape, as documented at a2a-protocol.org. The card has not yet been validated against a third-party A2A client, so we claim conformance to the written spec and not interoperability with any particular implementation.
- **Required Agent Card fields (v1.0 §4.4.1):** `name`, `description`, `supportedInterfaces`, `version`, `capabilities`, `defaultInputModes`, `defaultOutputModes`, `skills`.
- **JSON-RPC methods:** `message/send`, `tasks/get`, `tasks/cancel`.
- **Task states:** `submitted`, `working`, `completed`, `canceled` (single `l`), `failed` (plus `input-required`, `auth-required`, `rejected`, which this pipeline has no equivalent for — not invented).

## 2. Files Created / Changed
- **Created:** `src/api/a2a.py` — public `/.well-known/agent-card.json` route + authenticated `POST /a2a` JSON-RPC 2.0 router (`message/send`, `tasks/get`, `tasks/cancel`).
- **Changed (2 lines):** `src/api/app.py` — imported `a2a` and added `app.include_router(a2a.router)` right next to `studio.router` (before the SPA catch-all).
- **Created:** `tests/test_api/test_a2a.py` — 12 API tests (originally 6; 6 added in the Fixes pass) including schema, auth, role enforcement, actions log, unknown status, duplicate handling, JSON-RPC error codes, `message/send` → `tasks/get`, and forbidden-terms leak test.
- **Created:** `docs/reports/a2a-report.md` — this report.
- **Touched nothing else** in `feat/a2a`.

## 3. Auth Option Chosen
**Option (a) — existing session cookie + CSRF header (`current_session`).**
- Reuses `src/api/auth.py` (`cc_session` HttpOnly cookie + `x-csrf-token` header on `POST /a2a`) without weakening `current_session` for any route.
- Declared explicitly in `securitySchemes.sessionCookie` on the Agent Card.
- **Trade-off:** Demo-safe and minimal change — an operator with an active session drives calls. True machine-to-machine agent-to-agent calling without cookies/CSRF requires option (b) (a narrowly scoped environment-configured bearer token).

## 4. Real Live Verification Output
```text
GET /.well-known/agent-card.json -> HTTP 200 Content-Type: application/json
skills count: 8 streaming: False
POST /a2a (unauth) -> HTTP 401 {"code":"signed_out","message":"Please sign in."}
POST /a2a (auth, audit_chain_verification) -> HTTP 200
  id: r-768e97cbf70384ec state: completed history: 242 historyTotal: 242 historyTruncated: False artifact: audit_chain_verification
```
- Confirmed `Content-Type: application/json` (NOT `text/html` — SPA catch-all does not swallow `/.well-known/agent-card.json`).
- Confirmed unauthenticated `POST /a2a` returns `401`.
- Confirmed authenticated `POST /a2a` returns `200` with `state: completed`, `history`, and `audit_chain_verification` artifact.

## 5. Test & Lint Results
- `ruff check src/api/a2a.py src/api/app.py tests/test_api/test_a2a.py`: **All checks passed!**
- `pytest tests/test_api/test_a2a.py -q`: **12 passed** (0 failed; originally 6 passed before the Fixes pass).
  - Public card returns `200`, `application/json`, all v1.0 required fields present, 8 unique skills, `streaming: false`.
  - Forbidden-terms leak test (`src.api.sanitize.forbidden_terms()`) passed — zero model/provider/library names or secrets leaked.
  - Unauthenticated `POST /a2a` returns `401`.
  - Malformed JSON returns `-32700`; invalid JSON-RPC request returns `-32600`.
  - Unknown `tasks/get` id returns JSON-RPC error `-32001` (not `500`).
  - Authenticated `message/send` starts a run and returns `task.id` (`r-...`) with state `submitted`, and `tasks/get` returns it with history.

## 6. What Was NOT Implemented (and Why)
- **`message/stream` (SSE streaming):** Not wired in this thin facade; therefore `capabilities.streaming` is honestly set to **`false`**.
- **Push notifications / webhooks:** No webhook infrastructure exists in the repo; `capabilities.pushNotifications` is honestly set to **`false`**.
- **`input-required` / `auth-required` / `rejected` task states:** Pipeline statuses map strictly to `submitted`, `working`, `completed`, `canceled`, `failed`.
- **Option (b) bearer token machine auth:** Not implemented in favor of option (a) to keep the change minimal and avoid weakening session security.

## 7. Notes / Uncertainty Check
- All 8 skill descriptions are grounded directly in `src/api/app.py`, `src/api/readmodels.py`, `src/api/reference.py`, and `src/api/studio.py` and run through `src.api.sanitize.clean_obj()`.
- `policy_and_rule_comparison` explicitly states that unavailable bank policies report `not-compared` with a plain reason via `reference.snapshot_for_run()` (`policy_included`, `policy_reason`).
- `stateTransitionHistory: true` is truthfully backed by the full event list from `jobs.read_events(run_id, after=0)`.
- Noted: in the first implementation the history was capped at the last 50 events while the card claimed `stateTransitionHistory` without qualification. Fix 6 removed the cap, so the claim and the payload now agree.

---

## Fixes (6/6 Resolved on `feat/a2a`)

1. **Fix 1 — Role Guard on Mutating Methods (HIGH):** Added `_require_analyst()` in `src/api/a2a.py` enforcing `ctx.user.can("analyst")` (catching unknown roles safely as denied). Applied to `tasks/cancel` and `message/send` (when starting a new run). Returns HTTP `403` JSON-RPC error `-32003` (`"Your role does not allow this."`). Read paths (`tasks/get` and `message/send` with an existing `taskId`) remain on `current_session`.
2. **Fix 2 — Hash-Chained Actions Log (HIGH):** Added `_record_action()` in `src/api/a2a.py` appending directly to `readmodels.actions_log()` with the exact same record shape as `src/api/app.py:_action` (`ts`, `user_id`, `user_name`, `action`, `detail`, `run_id`) — zero circular import. Uses `"start_check"` on new runs and `"cancel"` on cancellations.
3. **Fix 3 — Unknown Status ≠ `"failed"`:** Replaced `.get(..., "failed")` with an explicit JSON-RPC error (`-32002`, `"Unknown task status: <raw>"`). Decision: failing loudly with the raw unmapped status avoids falsely claiming a run failed.
4. **Fix 4 — Duplicate Check + `allowDuplicate`:** Added `_find_duplicate(sha256)` in `src/api/a2a.py` checking `jobs.list_jobs()`. Returns HTTP `409` JSON-RPC error `-32004` with `data: {"code": "duplicate", "run_id": ...}` unless `params.allowDuplicate` is `true` (default `false`).
5. **Fix 5 — User Name Map:** Added `_user_names()` directly in `src/api/a2a.py` (reading `get_settings().resolved_users_file`) and passed it to `readmodels.run_summary(job, user, _user_names())`. No extra file moved or touched.
6. **Fix 6 — Full Un-Truncated `history`:** Removed the silent `events[-50:]` cap and returned the full event list along with `historyTotal` and `historyTruncated: false`.

### Live Verification Output (Post-Fix)
```text
AGENT CARD: 200 application/json skills: 8
UNAUTH /a2a: 401 {"code":"signed_out","message":"Please sign in."}
AUTH tasks/get: 200 state: completed history: 242 historyTotal: 242 historyTruncated: False
DUPLICATE message/send: 409 {'code': -32004, 'message': 'This exact file was already checked. Open the earlier result or check it again.', 'data': {'code': 'duplicate', 'run_id': 'r-768e97cbf70384ec'}}
```

### Test Counts (Before → After)
- `ruff check src/api/a2a.py tests/test_api/test_a2a.py`: **All checks passed!**
- `pytest tests/test_api/test_a2a.py -q`: **6 passed → 12 passed** (0 failed).
  - Added tests for below-analyst denied on `message/send` (403) and `tasks/cancel` (403), below-analyst allowed on `tasks/get`, `start_check` written to `actions_log()` with matching shape, unmapped status not reported as `"failed"`, and duplicate rejection (409) + `allowDuplicate: true` override.

### Files Changed
- `src/api/a2a.py`
- `tests/test_api/test_a2a.py`
- `docs/reports/a2a-report.md`
- **No other files touched.**

---

## Part B — Third-Party Spec Validation
- **Not run in this pass.** No third-party A2A client SDK or external schema validator was installed/run prior to the call (avoiding unrequested installs to the environment). As stated in Section 1, we claim conformance to the written A2A v1.0 specification at `a2a-protocol.org`, not verified interoperability with an external client.

## Open items
1. `_user_names()` now exists in both `src/api/app.py` and `src/api/a2a.py` as identical copies. They must be kept in sync; a shared helper would be better.
2. The actions-log test asserts the six keys are present but does not compare a record created through `/a2a` against one created through `POST /api/runs`. The shapes were confirmed identical by reading the code.
3. `historyTruncated` is hardcoded `false`. It is accurate today because there is no cap, but it cannot detect truncation if a cap is ever reintroduced.

