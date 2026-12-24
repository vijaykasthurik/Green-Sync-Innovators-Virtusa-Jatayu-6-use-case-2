# Handover to Akash S M (24 December 2026)

From Vijay. Numbers below are from `main` at `3709f22`, on one Windows 11 laptop.

## Start here

1. **PR #28 was merged after the runs below.** It fixes two of the 5 Python failures; that test
   file passes on `main` (4/4). The full suite was not rerun. The other 3 are older failures.
2. **`users-issues-rollout.spec.ts` still fails**, now at line 52 (details below).
3. **Denipal's items E and F** were requested in a comment on #23. No follow-up PR had arrived when
   this was written.

## Merged

| PR | What |
|---|---|
| #24 | Eight UI fixes; issue actions take the actor (user id) from the session |
| #23 | Demo users need sign-in; `list_open_issues_summary`; unused modules deleted |
| #25 | Rollout engine on the real rule store; `RuleStore.import_live` for pre-existing rules |
| #26 | Rollout store follow-up, ADR-0003, ruff fixes |
| #27 | Studio live preview falls back to the policy PDF |

#23 conflicted with #24 in `docs/contracts/REQUESTS.md` section 8. The settled text was kept.

## Test results

| Check | Result |
|---|---|
| `python -m pytest tests -q -rfEs` | 619 tests: **607 passed, 5 failed, 7 skipped** |
| Web unit tests | 53/53 passed |
| Web build | passed |
| Playwright Chromium, whole suite | **42 passed, 1 failed, 2 skipped** (perf) |
| `users-issues-rollout.spec.ts` alone, with trace | **failed** |

Not run: Firefox, performance spec, Docker image.

### Python failures

| Test | Cause |
|---|---|
| `test_issue_rollback.py::test_an_admin_rolls_back_from_the_issue` | sends `actor`; fixed in #28 |
| `test_issue_rollback.py::test_a_rollback_that_is_refused_leaves_the_rule_and_the_issue_alone` | same; fixed in #28 |
| `test_held_out_reproducibility.py` (checksum mismatch) | older failure; see `REQUESTS.md` item 5a |
| `test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_...` | older failure |
| `test_ocr.py::test_kvb_page_25_recovers_4x60_table` | older failure |

All 7 skips: ocria-nano weights are not on this machine.

### The rollout spec

It now gets past line 47: the admin queue shows the reported issue and "Rollback armed".

```
Error: Timed out 10000ms waiting for expect(locator).toBeDisabled()
Locator: getByRole('button', { name: /Stage 50 percent/i })
Expected: disabled
Received: enabled
    at e2e\users-issues-rollout.spec.ts:52:27
```

It was not a 403. `GET /api/admin/dashboard` returned `rollout.value: null`, reason "no rollout is in
progress and no live version can be rolled back". With no rollout there are no blocked gates, so the
page leaves the stage buttons enabled. The spec expects a rollout in progress and its test data does
not start one. The spec was not changed, and the analyst role boundary was not reached.

Run from the repo root, in PowerShell:

```
$env:NODE_PATH = "$PWD\web\node_modules"
node web\node_modules\@playwright\test\cli.js test e2e/users-issues-rollout.spec.ts -c e2e/playwright.config.ts --project=chromium --trace=on
```

The trace from this run is on Vijay's laptop, not in the repo:
`Desktop\VirtusaMaadu\e2e-rollout-trace\trace.zip`.

## Known gaps still open

**Issues and rollout**
- `src/api/issues.py` builds its own `IssueStore` and `AuditLog` instead of using the ones from
  `app.py` (item E). Rollback from the queue is wired in `app.py` (item F).
- `AdminPage.tsx` replaces each issue's `rule_id`, `rule_version`, `stage` and `reported_at` with
  values from the rollout, or "now". With no rollout the queue shows "v0, stage 0%" although the API
  sent version 7.
- The docstring of `rollback_for_issue` in `lifecycle.py` still says the actor is typed in the
  request. It now comes from the session.
- Gates are checked at the API boundary only (ADR-0003). `import_live` puts a rule live without
  gates, by design; it is recorded as `not_run`.
- `src/api/rulebook.py` (lines 197, 210) records the e-mail as actor, not the user id.

**Studio**
- The preview fallback from #27 applies to any out-of-range page when the run has a policy PDF, so a
  reference policy page can appear where an uploaded page was asked for.

**Tooling and coverage**
- Playwright from this laptop needs `NODE_PATH=web\node_modules`, and a path starting `C:\`
  (capital C).
- Two Chromium specs (edge hover tooltip, cmd-K) failed once on an earlier run today and passed on
  rerun and in this run.
- `e2e/perf.spec.ts:79` waited for "224 events" when the header showed 222. Not rerun today.
- Docker image and `import liteparse` inside it: not verified.
- Screens narrower than 1024px: not verified.
- No live AI run was made to check model aliasing.
- The repo is public by decision; older files and git history still carry provider and model names.
