# VINCARA OS: final project report

Commit examined: `d2aeaa5` (`main`). Date: 25 December 2026. Everything below was read, run or called on that commit unless a line says otherwise.

**How to read the claims**

- `path:line` is a place in the code. A named test or command can be rerun.
- **Seen** means it was run or called for this report.
- **Read** means it was established from the code only.
- **Not verified** means exactly that.

**The short version**

- The first half of the product, from a PDF to a reviewed list of findings, has screens.
- The second half, from a rule draft to a live rule, works through the API. Its rollout and rollback controls have screens. Drafting, backtesting, signing and starting shadow do not.
- **The two halves are not joined.** Accepting a suggested change records a decision and creates no draft. A new analysis compares the circular with a rule file in the repository, not with the rules that are live in the rule store.
- Five defects in section 8 should be fixed before anyone relies on the rollout. The most serious is that holding or acknowledging a critical issue lifts the block that issue placed on the rollout.

## 1. What the product does

A bank regulator publishes circulars. Each may oblige a bank to change something: a limit, a deadline, a condition. The bank must decide whether the circular applies, find every policy and every automated decision rule it touches, change them, prove the change is right, and be able to undo it.

Three things go wrong when this is done by hand:

1. An obligation is missed or misread.
2. The policy document is updated but the rule the computer runs is not. The document passes review every year while the system does something else. This is called drift.
3. A rule change goes live for every customer at once, and nobody can show who approved it or what it did.

The product takes the circular as a PDF, extracts each obligation with the exact sentence that proves it, compares it with the bank's policy and with its rules, and shows a reviewer the differences. For a rule change it provides a controlled path: replay against past decisions, three separate signatures, a silent trial on live traffic, a staged release and a rollback.

**Who uses it**

| Person | Their job here |
|---|---|
| Analyst | Uploads circulars, reviews what was extracted, drafts and tests rule changes |
| Approver | Accepts or rejects suggested changes on analyses that somebody else started |
| Compliance, Risk, IT | Each signs one part of the approval of a rule version |
| Admin | Moves a rule through the rollout, handles issues, rolls back |
| Viewer | Reads |

**What makes it different**

- *AI interprets, code verifies, humans authorise.* Agents propose. A quote that is not in the source, character for character, is rejected by code (`src/checks/c1_grounding.py`).
- It makes the comparison most tools skip: policy against rule.
- It is built to say "unknown". A monitor with no data reports unknown, not green, and unknown blocks a rollout (`src/rollout/monitors.py`).
- Audit records are append-only and hash-chained (`src/audit/c6.py`).

The bank, the borrowers and the decision history are synthetic demonstration data (`src/mockbank/`, `src/users/`). Nothing here is connected to a real bank system.

## 2. How it works, end to end

### 2.1 From circular to findings

One analysis is one worker process. `src/api/jobs.py` queues and supervises it, `src/api/worker.py` runs it, and the work is `run_end_to_end` in `scripts/run_pipeline.py`. The result is one `artifact.json` for the run plus an audit database.

| Stage | What it does | Files | Produces |
|---|---|---|---|
| Intake | Checks the uploaded PDF, hashes it, spots a repeat, classifies pages | `src/api/uploads.py`, `src/ingestion/validate.py` | A staged upload with page counts |
| Feed watcher | Polls the regulator's feed once, fetches and stores new circulars | `src/ingestion/watcher.py:153` | Stored documents. **Nothing in the product calls it** (section 4) |
| Relation | Works out whether a circular amends or replaces a known one | `src/ingestion/relation.py` | A relation on the document record |
| Document reading | Decides per region whether text is native or needs optical reading, orders it, extracts tables, splits it into clauses with page positions | `src/docintel/router.py`, `signals.py`, `layout.py`, `tables.py`, `merge.py`, `segment.py`, `ocr/`, joined in `src/docintel/api.py` | A document record and a clause registry |
| Context pack | Gives the second reader the clause, its neighbours and defined terms, and nothing from the first reader | `src/docintel/pack.py`, `src/orchestrator/broker.py` | Context packs |
| Extraction and agreement | The first reader extracts, the second reads blind, code compares them | `src/orchestrator/machine.py` | Agreed, disputed and rejected obligations |
| Applicability | Does this apply to this bank: true, false or unknown | `src/checks/c4_applicability.py`, `src/knowledge/profile.py` | A verdict, and a debate where needed |
| Comparison | Three comparisons, field by field | `src/checks/c5_diff.py`, `src/knowledge/index.py` | A difference report per obligation |
| Findings | Scores, orders and explains | `src/report/findings.py`, `src/report/risk.py`, `src/agents/a6_gap_analyst.py` | Findings and suggested changes |

Orchestration is in `src/orchestrator/pipeline.py`. Where an agent cannot settle something, `src/orchestrator/escalation.py` records a question for a person.

**The six agents** (`src/agents/`)

| Agent | Job |
|---|---|
| A1 Extractor (`a1_extractor.py`) | Turns clauses into obligations, each with an exact quote |
| A2 Blind Verifier (`a2_verifier.py`) | Reads the same clauses without seeing A1's answer |
| A3 Advocate (`a3_advocate.py`) | Argues that an unclear obligation does apply |
| A4 Challenger (`a4_challenger.py`) | Argues that it does not |
| A5 Adjudicator (`a5_adjudicator.py`) | Rules between them, as a recommendation |
| A6 Gap Analyst (`a6_gap_analyst.py`) | Explains a difference and drafts a suggested change |

A3, A4 and A5 run only when applicability is unknown, the clause is marked high impact, A1 and A2 disagreed, or there are several exceptions (`should_trigger_debate` in `a5_adjudicator.py`).

**The six code checks**

| Check | Job | File |
|---|---|---|
| C1 | Is the quote in the source exactly, on text good enough to rely on | `src/checks/c1_grounding.py` |
| C2 | Re-reads the number in the quote with fixed patterns and compares it with the extracted one | `src/checks/c2_double_read.py` |
| C3 | Compares A1 with A2, and separately looks for clauses that sound like obligations but produced none | `src/checks/c3_comparator.py`, `c3_coverage.py` |
| C4 | Applicability with three possible values | `src/checks/c4_applicability.py` |
| C5 | Field-by-field difference | `src/checks/c5_diff.py` |
| C6 | Append-only, hash-chained audit log | `src/audit/c6.py` |

**The three comparisons:** circular with policy, circular with rule, policy with rule (drift). The policy comparisons need a local embedding service. When it is unreachable, the default setting leaves the policy out and says so (`policy_decision` in `src/api/reference.py`).

### 2.2 From findings to a live rule

| Stage | What it does | Files | Produces |
|---|---|---|---|
| Decision on a change | An approver accepts or rejects a suggested change | `src/api/decisions.py` | A decision and an audit entry. **No draft** |
| Rule draft | Stores a new version as a draft | `src/api/rules.py`, `src/store/rules.py` | A draft version |
| Backtest | First reproduces past decisions with the rules of the time (the self-test), then replays them with the draft. Refuses to score if the self-test fails | `src/backtest/harness.py`, `src/backtest/service.py` | Which decisions change, and in which direction |
| Impact and validators | Who is affected, and four checks: structure, source quote, conflict, regression | `src/impact/analysis.py`, `src/validation/validators.py` | A passed or blocked gate with a reason |
| Gate 2 | Compliance, Risk and IT each sign or reject | `src/gate2/signatures.py` | Signatures, and waiting, passed or rejected |
| Shadow | Evaluates the candidate on live applications and never applies it | `src/shadow/service.py` | Agreements, differences, and whether enough was seen |
| Staged rollout | Four stages, one step at a time, each moved by an admin | `src/rollout/service.py`, `cohorts.py` | A live version for part, then all, of the customers |
| Monitoring | Decisions made, critical issues, error rate, disagreement with the previous version | `src/rollout/monitors.py`, `issues_adapter.py` | Green, red or unknown, each with a reason |
| Rollback | Restores the previous stable version. No gate can refuse it | `src/rollout/service.py:268` | The earlier version live again |

The order the code enforces:

- Shadow needs a passing backtest against the current live version (`start_shadow` in `src/shadow/service.py`).
- The first rollout stage needs Gate 2, enough shadow coverage, no unexplained difference and no open critical issue (`_promotion_blocks` and `_why_not_up` in `src/rollout/service.py`).
- Gate 2 has no place in that order. A version can be signed before it is backtested (section 8).

`src/mockbank/app.py` stands in for the bank's application. It decides with the version a customer should get at the current stage. `src/api/lifecycle_artifact.py` copies lifecycle results back into the runs that read the same circular.

## 3. The roles, and what each can actually do

There are seven roles (`src/api/auth.py:31`). This table is the result of **calling the API as each role** with a signed-in session on a throwaway data folder. It is not derived from the rank table.

| Action | Viewer | Compliance | Risk | IT | Analyst | Approver | Admin |
|---|---|---|---|---|---|---|---|
| Read runs, rules, rollout, issues, admin summary | yes | yes | yes | yes | yes | yes | yes |
| Mark a page reviewed | **yes** | **yes** | **yes** | **yes** | yes | yes | yes |
| Upload, start or cancel an analysis | no | no | no | no | yes | yes | yes |
| Accept or reject a suggested change | no | no | no | no | no | yes ¹ | yes ¹ |
| Create a draft, run a backtest, revise a rejected version | no | no | no | no | yes | yes | yes |
| Submit a demonstration loan application | no | no | no | no | yes | yes | yes |
| Report an issue | no | no | no | no | yes | yes | yes |
| Start shadow | no | yes | no | no | no | no | yes |
| Retire a draft | no | yes | no | no | no | no | yes |
| Sign the Compliance leg | no | **yes** | no | no | no | no | **no** |
| Sign the Risk leg | no | no | **yes** | no | no | no | **no** |
| Sign the IT leg | no | no | no | **yes** | no | no | **no** |
| Move a rollout stage, roll back | no | no | no | no | no | no | yes |
| Act on an issue, fetch the rulebook, decide a rulebook update | no | no | no | no | no | no | yes |

¹ Not on an analysis they started. An approver deciding on their own run received 403 `maker_checker`. For an admin, the first change had already been decided by the approver, so the admin's call reached the "already decided" answer. That shows the role check passed.

Limits of the test: "start" was called with an invalid upload, so what was seen is the role check, not a completed run. "Cancel" was called on a finished run.

**Where it is enforced.** Two places, both in the backend:

1. `require(...)` on the route (`src/api/auth.py:213`) for uploads, runs, drafts, backtests, revisions, issues and the rulebook.
2. Inside the service, where the rule depends on more than rank: `src/api/decisions.py`, `src/gate2/signatures.py:110`, `src/rollout/service.py:109`, `src/store/rules.py:340`.

Called without a session, every endpoint answered 401 except sign-in, the session check and the health check. The live event streams were left out of that sweep.

**Gate 2, and why rank does not override it.** The signing function compares the signer's role with the leg by equality (`src/gate2/signatures.py:110`). It never asks who outranks whom. An admin calling any of the three legs received 403. A person who has signed one leg of a version cannot sign another: the second attempt received 409. The database also allows only one signature per leg and one per person for each version (`gate2_signatures` in `src/rollout/ledger.py`). That was read, not attacked directly.

This matters because the admin controls the release. If rank could sign, one person could approve a rule and release it. The limit of this protection is identity: a person given two accounts is two people to the system. Accounts are created only from the command line (`src/api/users.py`).

**One mismatch with the documents.** `docs/PROJECT_OVERVIEW.md` says a compliance officer reviews the findings and decides. The API gives that decision to approvers and admins. The Compliance role received 403.

## 4. Capability map

- **HAS SCREEN**: a person can do it in the web app.
- **PARTIAL**: a screen exists but does not do the whole job.
- **API ONLY**: works when called, but no screen reaches it.
- **CODE ONLY**: code exists that neither the API nor the web app calls. For a user it is not built.
- **NOT BUILT**: no code, or only a fixed placeholder.

### Intake

| Capability | Endpoint | State |
|---|---|---|
| Upload a circular, see checks, page counts and duplicates | `POST /api/uploads`, `GET /api/uploads/{token}` | HAS SCREEN |
| Start an analysis | `POST /api/runs` | HAS SCREEN |
| Cancel an analysis | `POST /api/runs/{id}/cancel` | HAS SCREEN |
| Pick up new circulars from the regulator's feed | none (`src/ingestion/watcher.py:153`) | CODE ONLY |
| Schedule that pickup | none | NOT BUILT |
| Retry a failed analysis in one step, or delete one | none | NOT BUILT |

### Reading and analysis

| Capability | Endpoint | State |
|---|---|---|
| Follow an analysis live, replay it, read its log | `GET /api/runs/{id}/events`, `GET /api/studio/runs/{id}/events` | HAS SCREEN |
| Inspect a page: image, regions, text, confidence | `GET /api/studio/runs/{id}/pages/{page}` and `/image` | HAS SCREEN |
| See obligations with their source sentence | `GET /api/studio/runs/{id}/obligations` | HAS SCREEN |
| See gaps and comparisons | `GET /api/runs/{id}/requirements`, `GET /api/studio/runs/{id}/metrics` | HAS SCREEN |
| Compare with the bank's policy | part of a run | HAS SCREEN when the embedding service is up. Seen only on a recorded run |
| See the run's audit trail and whether its chain verifies | `GET /api/runs/{id}/audit` | HAS SCREEN |
| Compare with the rules that are live now | none (`src/api/config.py:47` names a file) | NOT BUILT |
| Open or download the original PDF | `GET /api/runs/{id}/document` | API ONLY |
| List the AI calls a run made | `GET /api/studio/runs/{id}/calls` | API ONLY |
| Download the results as a report | none | NOT BUILT |
| Report references missing from the loaded documents | requested in `docs/contracts/ARTIFACT_REQUESTS.md` | NOT BUILT: the requested keys are absent from `src/` |
| Double-read numbers on optically read pages | none (`src/docintel/numbers.py:220`) | CODE ONLY |
| Unblock work stuck inside a run | none (`src/orchestrator/watchdog.py:7`) | CODE ONLY. A separate supervisor does end stuck runs |

### Review and decisions

| Capability | Endpoint | State |
|---|---|---|
| Mark a page reviewed | `POST /api/studio/runs/{id}/reviews` | HAS SCREEN |
| Accept or reject a suggested change | `POST /api/runs/{id}/changes/{cid}/decision` | HAS SCREEN |
| See every change waiting for me, across runs | none | NOT BUILT |
| Confirm that a finding itself is correct, separately from authorising work | none (`src/report/findings.py:114`) | CODE ONLY, used by the retired interface `src/ui/app.py` |
| Correct a wrong extraction | none (`src/report/findings.py:166`) | CODE ONLY, same |
| Assign, comment, notify | none | NOT BUILT |

### Rule lifecycle

| Capability | Endpoint | State |
|---|---|---|
| Turn an accepted change into a draft | none (`src/rules/writer.py`) | CODE ONLY, and wrong for a common case (section 8) |
| Create a draft by hand | `POST /api/rules/{id}/versions` | API ONLY |
| Read a rule and its versions | `GET /api/rules/{id}`, `GET /api/rules/{id}/versions` | API ONLY |
| List all rules, or all drafts | none | NOT BUILT |
| Retire a draft or a shadow version, withdraw a rule | `PATCH /api/rules/{id}/versions/{v}/status` | API ONLY |
| Run a backtest | `POST /api/backtest/{id}/{v}` | API ONLY |
| Read backtest, impact and validator results | `GET /api/backtest/{id}/{v}` | API ONLY |
| Read the signatures on a version | `GET /api/gate2/{id}/{v}` | API ONLY. The dashboard shows which legs signed for one version only |
| Sign or reject | `POST /api/gate2/{id}/{v}/sign` | API ONLY |
| See what is waiting for my signature | none | NOT BUILT |
| Revise a rejected version | `POST /api/gate2/{id}/{v}/revise` | API ONLY |
| Start shadow | `POST /api/shadow/{id}/{v}/start` | API ONLY |
| Read shadow results and coverage | `GET /api/shadow/{id}/{v}` | API ONLY |
| See the rule lifecycle's own audit trail | none. It is recorded in `src/store/rules.py` and `src/rollout/ledger.py` | NOT BUILT |

### Rollout, monitoring and issues

| Capability | Endpoint | State |
|---|---|---|
| See the current rollout, its stage and what blocks it | `GET /api/admin/dashboard` | HAS SCREEN, for one rule |
| Follow several rollouts at once | `GET /api/rollout/{id}` answers per rule | API ONLY |
| Move a stage | `PATCH /api/rollout/{id}/stage` | HAS SCREEN |
| Roll back | `POST /api/rollout/{id}/rollback` | HAS SCREEN |
| Read each monitor with its reason | `GET /api/rollout/{id}` | API ONLY. Screens show one overall word |
| See which customers are in a stage | `GET /api/demo/users`, `GET /api/rollout/{id}/cohort` | HAS SCREEN through the first |
| See a borrower's current decision and the sentence behind it | `GET /api/mockbank/user/{id}/current` | HAS SCREEN |
| Submit a loan application | `POST /api/mockbank/decide` | API ONLY |
| Report an issue | `POST /api/issues` | HAS SCREEN, only for a borrower who already has a decision |
| See open issues | `GET /api/admin/dashboard` | HAS SCREEN |
| See past issues, filter, open one | `GET /api/issues`, `GET /api/issues/{id}` | API ONLY |
| Acknowledge or hold an issue | `PATCH /api/issues/{id}/action` | HAS SCREEN |
| Roll back because of an issue and close it | `PATCH /api/issues/{id}/action` with `roll_back` | PARTIAL: the button calls a different endpoint and the issue stays open |
| Mark an issue resolved | none. The status exists in `src/issues/models.py:10` and no action sets it | NOT BUILT |

### Rulebook, administration and operations

| Capability | Endpoint | State |
|---|---|---|
| Fetch rulebook changes | `POST /api/rulebook/fetch` | HAS SCREEN, but the source is one fixed entry in the code, so it can never find a change (`src/rulebook/source.py:14`) |
| Approve or reject a rulebook change | `PATCH /api/rulebook/updates/{id}/decision` | PARTIAL: shows two at most, and see above |
| Read rulebook entries and past decisions | `GET /api/rulebook/entries`, `GET /api/rulebook/updates` | API ONLY |
| Three-way comparison on the dashboard | none | NOT BUILT: the policy side is fixed to empty (`web/src/scenes/DemoDashboard.tsx:184`). The comparison inside a run is real |
| Create, change or disable a user, reset a password | none. The command line can add and list | NOT BUILT |
| Replace the bank profile, policy or rules | none. Paths are environment variables | NOT BUILT. `GET /api/reference` lists them read-only |
| Load the bank's starting rules | none (`python -m src.mockbank.seed`) | Command line only. Without it the rule store is empty |
| Health check | `GET /api/health` | API ONLY, intended for the container |

## 5. The API surface

All 60 endpoints in the API's own description. "Session" means any signed-in user. **Called** means a component that a screen uses calls it, not merely that a function for it exists. Every state-changing call also needs the session's anti-forgery token.

### Called by the web app

| Method | Path | Role |
|---|---|---|
| GET | `/api/auth/session` | public |
| POST | `/api/auth/login` | public |
| POST | `/api/auth/logout` | session |
| POST | `/api/uploads` | analyst or above |
| GET | `/api/uploads/{token}` | analyst or above |
| GET | `/api/runs` | session |
| POST | `/api/runs` | analyst or above |
| GET | `/api/runs/{run_id}` | session |
| POST | `/api/runs/{run_id}/cancel` | analyst or above |
| GET | `/api/runs/{run_id}/events` | session |
| GET | `/api/runs/{run_id}/requirements` | session |
| GET | `/api/runs/{run_id}/changes` | session |
| POST | `/api/runs/{run_id}/changes/{change_id}/decision` | approver or admin, not the run's starter |
| GET | `/api/runs/{run_id}/audit` | session |
| GET | `/api/reference` | session |
| GET | `/api/studio/trend` | session |
| GET | `/api/studio/runs/{run_id}/events` | session |
| GET | `/api/studio/runs/{run_id}/metrics` | session |
| GET | `/api/studio/runs/{run_id}/pages` | session |
| GET | `/api/studio/runs/{run_id}/pages/{page}` | session |
| GET | `/api/studio/runs/{run_id}/pages/{page}/image` | session |
| GET | `/api/studio/runs/{run_id}/obligations` | session |
| GET | `/api/studio/runs/{run_id}/reviews` | session |
| POST | `/api/studio/runs/{run_id}/reviews` | session (defect, section 8) |
| GET | `/api/admin/dashboard` | session |
| GET | `/api/admin/events` | session |
| POST | `/api/rulebook/fetch` | admin |
| PATCH | `/api/rulebook/updates/{update_id}/decision` | admin |
| PATCH | `/api/rollout/{rule_id}/stage` | admin |
| POST | `/api/rollout/{rule_id}/rollback` | admin |
| GET | `/api/demo/users` | session |
| GET | `/api/mockbank/user/{user_id}/current` | session |
| POST | `/api/issues` | analyst or above |
| PATCH | `/api/issues/{issue_id}/action` | admin |

### Not called by the web app

| Method | Path | Role | Why |
|---|---|---|---|
| GET | `/api/rules/{rule_id}` | session | UI gap |
| GET | `/api/rules/{rule_id}/versions` | session | UI gap |
| POST | `/api/rules/{rule_id}/versions` | analyst or above | UI gap |
| PATCH | `/api/rules/{rule_id}/versions/{version}/status` | admin; compliance for a draft | UI gap |
| POST | `/api/backtest/{rule_id}/{version}` | analyst or above | UI gap |
| GET | `/api/backtest/{rule_id}/{version}` | session | UI gap |
| GET | `/api/gate2/{rule_id}/{version}` | session | UI gap |
| POST | `/api/gate2/{rule_id}/{version}/sign` | the role that matches the leg | UI gap |
| POST | `/api/gate2/{rule_id}/{version}/revise` | analyst or above | UI gap |
| POST | `/api/shadow/{rule_id}/{version}/start` | compliance or admin | UI gap |
| GET | `/api/shadow/{rule_id}/{version}` | session | UI gap |
| GET | `/api/rollout/{rule_id}` | session | UI gap: per-monitor reasons |
| POST | `/api/mockbank/decide` | analyst or above | UI gap |
| GET | `/api/issues` | session | UI gap: past issues |
| GET | `/api/issues/{issue_id}` | session | UI gap |
| GET | `/api/rulebook/entries` | session | UI gap |
| GET | `/api/rulebook/updates` | session | UI gap: past decisions |
| GET | `/api/runs/{run_id}/document` | session | UI gap: the original PDF |
| GET | `/api/studio/runs/{run_id}/calls` | session | UI gap: a client function exists and nothing uses it |
| GET | `/api/runs/{run_id}/requirements/{rid}` | session | Unused: the obligations endpoint covers it |
| GET | `/api/runs/{run_id}/comparisons` | session | Unused: the comparisons tab uses other endpoints |
| GET | `/api/runs/{run_id}/pages` | session | Unused: replaced by the studio pages endpoint |
| GET | `/api/runs/{run_id}/events/log` | session | Unused: replaced by the studio events endpoint |
| GET | `/api/rollout/{rule_id}/cohort` | session | Unused: the borrower screen uses the demo users endpoint |
| GET | `/api/auth/me` | session | Unused: replaced by the session check |
| GET | `/api/health` | public | Not a gap: for the container health check |

## 6. What is proven, and how

All runs below were made on 25 December 2026 on one Windows machine, on commit `d2aeaa5`.

### Test results

| Suite | Command | Result |
|---|---|---|
| Web type check, lint, production build | `npm run typecheck`, `lint`, `build` in `web/` | clean |
| Python lint, whole repository | the linter configured in `pyproject.toml` | clean |
| Web unit tests | `npm test` in `web/` | 55 passed |
| Python: API, rollout, rules, rulebook, shadow, users | the matching folders under `tests/` | 211 passed |
| Python: everything else except document reading | the rest of `tests/` | 257 passed, 1 failed, 2 skipped |
| Python: document reading | `tests/test_docintel` | 140 passed, 2 failed, 7 skipped |
| Browser suite, Chromium | `make e2e` (run here in four parallel parts) | 42 passed, 1 failed, then passed when repeated |
| Browser suite, Firefox | same | 41 passed, 2 failed, then passed when repeated |

The Python suite has 620 tests. Final result: **608 passed, 3 failed, 9 skipped.** The four parts first ran at the same time and showed six failures. The five that did not come from a missing service were run again alone: three passed and two failed again. The three had failed because pages passed their time limit on an overloaded machine (defect 20).

### Failing

| Test | What is known |
|---|---|
| `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` in `tests/test_e2e/test_track_b_round3_fixes.py` | Needs the local embedding service, which was not running (defect 21) |
| `test_kvb_page_25_recovers_4x60_table` in `tests/test_docintel/test_ocr.py` | One line of a scanned table scores below the reading-quality gate. Failed again when run alone |
| `test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` in `tests/test_docintel/test_api_and_pack.py` | A quote expected in the text was not found by the exact-match search. Failed again when run alone |

The cause of the last two is **not verified**. The primary optical reader is not installed on this machine, which may explain them. They need one run on a machine that has it.

**Browser tests that failed once.** Three different tests failed in the full runs. Each was then run three times on its own and passed every time, so they are intermittent. The reason is not verified.

- Chromium: the edge tooltip at the largest size (`e2e/edge-hover-label.spec.ts`).
- Firefox: the command palette jump (`e2e/studio.spec.ts`).
- Firefox: the workbench ticker at the middle size (`e2e/workbench-ticker.spec.ts`).

**The performance test** (`make perf`) failed both of its cases. It stops at `e2e/perf.spec.ts:79`, waiting for an event count on the live page. In the current source that wording was found only in the log panel, so the test appears to be out of date. It never reached a measurement, so live-view performance is **not verified**.

### Skipped

- Seven document-reading tests: the weights for the primary optical reader are not installed on this machine. Every scanned-page result here therefore comes from the fallback reader.
- Two knowledge tests: the local embedding service was not running.

### What the browser suite covers

It runs the built app against the real API with **recorded** analyses. It does not run an analysis.

- `e2e/users-issues-rollout.spec.ts`: a borrower's critical issue is reported, appears for the admin, arms rollback and blocks a later rollout stage. This is the only browser test of the second half. It does not click rollback, move a stage successfully, or sign anything. Drafting, backtest, signing and shadow are done by its setup script through the API (`e2e/seed_api_data.py`).
- `e2e/studio.spec.ts`: command centre, upload checks, live replay, page inspector, and one change accepted by a second person and found in the audit.
- The other files check layout, colour, navigation and the live view at several sizes.

No browser test signs in as Compliance, Risk, IT or Viewer.

### Walked by hand

The server was started on throwaway data and driven in a real browser by a script written for this report. The results were read back, and several screens were looked at.

| Walked | Seen |
|---|---|
| Admin: every page, all five review tabs of one recorded run, live view, page inspector | All opened. No failed request, no script error |
| Viewer, Compliance, Approver: home, new analysis, dashboard, admin, changes tab | All opened, **including the admin screen with all its controls, for every role** |
| Viewer ticks a page as reviewed | Accepted (200) |
| Viewer presses "Fetch Rulebook" | Refused (403), message shown |
| Analyst reports a critical issue | Recorded |
| Approver accepts a suggested change | Recorded |
| Admin holds "Roll back" on that issue | The rule went back a version. **The issue still said open** |

**Not walked:** the Risk and IT roles in a browser, the full page set as Analyst, moving a stage from a screen, rejecting a change, narrow or mobile sizes, assistive technology.

### Never run

- **Docker has never been built by anyone.** There is no Docker on this machine, and `docs/reports/deployment-status.md` says the same of every team machine. `docker-compose.yml` and both files in `docker/` are unproven.
- **A live analysis was not run for this report.** No AI credentials are configured here. Whether a fresh circular goes through the current commit from start to finish is **not verified**.
- **There is no automated live test.** `make e2e-live` names `live.spec.ts`, and that file does not exist in `e2e/`.
- The policy comparison was not run fresh, because the embedding service was not running.
- There is no continuous integration: the repository has no `.github` folder. Nothing runs the tests when code is merged.
- Load, several people working at once, backup and restore, and an outside security review: no evidence was found.

## 7. Decisions on the record

| Record | Decision | Why |
|---|---|---|
| `docs/adr/0001-ocr-cascade-non-raising-result.md` | A failed optical read returns a result that says what failed, instead of raising an error | An error would collapse every kind of failure into one. "Empty" and "failed" are different facts |
| `docs/adr/0002-promotion-only-through-rollout.md` | A shadow version goes live only through the staged rollout | A second route skipped the issue check, the stage order and the waiting time |
| `docs/adr/0003-gates-verified-at-api-boundary.md` | Gates are computed in the API layer. The rule store only stores | Keeps the store simple. The cost is that any new caller of the store must compute the gates itself |
| `docs/adr/0004-stages-10-12-api-demo-narration.md` | Signing, shadow start and backtest stay API only for the demonstration, and this is said openly | Three rushed screens were judged a bigger risk than an honest gap |
| `docs/adr/0005-keep-same-family-primary-disclosed.md` | Both readers keep using models from one family, and this is disclosed | A trial with a different family missed an obligation the current pair found |

ADR 0002 has one outdated line. It says promotion is refused until an issue has been recorded. An empty but intact issue list now passes (`src/rollout/issues_adapter.py`).

**Limitations kept and disclosed**

- **The two readers are not independent.** Agreement between A1 and A2 is weaker evidence than the design intends. The product shows this caveat, and `docs/PROJECT_OVERVIEW.md` still lists different families as a settled decision.
- **The held-out accuracy result is not independent.** The instructions to the reader were changed after its errors on that set were studied, and the set was then run again. It must not be quoted as performance on unseen circulars.
- **No automatic retry when the readers disagree.** The design describes retries. The setting is zero (`src/orchestrator/machine.py:35`), so a disagreement goes to debate or to a person.
- **The bank is synthetic.** History, borrowers and cohorts are generated or fixed.
- **The minimum time per rollout stage is short for demonstration** and can be shortened further with an environment variable. The API returns the value in force.
- **The audit log is hash-chained, not signed.** `docs/PROJECT_OVERVIEW.md:95` says signed. A chain shows an edit in the middle. It does not stop someone with full database access from rebuilding the whole chain.

## 8. Known defects

Nothing here was fixed while writing. "Seen" means reproduced on this commit.

### Fix before relying on the rollout

| # | Defect | Where | Evidence |
|---|---|---|---|
| 1 | **Holding or acknowledging a critical issue lifts its block on the rollout and disarms rollback.** The check looks only for status "open", so "Hold" does the opposite of what it says | `src/issues/store.py:262` | Seen: the block named the issue, and was gone after "hold" |
| 2 | **The issue's rollback button leaves the issue open and uses the wrong rule.** It calls the general rollback with the rule currently on screen, not the issue's rule. Afterwards the issue's own rollback action is refused if no earlier version is left | `web/src/scenes/AdminPage.tsx:121`, `:134` | Open issue: seen in the browser. Refusal: seen through the API. Wrong rule: read, because the demonstration data has one rule in rollout |
| 3 | **The rulebook decision accepts any name as the person who decided.** The audit can name somebody who did nothing | `src/api/rulebook.py:210` | Seen. Fixed on `fix/rulebook-actor`, not merged |
| 4 | **A version can be signed by all three legs before it has been backtested.** People sign without evidence. Shadow still refuses it, so it cannot go live this way | `src/gate2/signatures.py:79` | Seen: three signatures, status passed, then shadow refused. Whether the API should refuse is an open decision for the backend owner |
| 5 | **Any signed-in user, including a viewer, can mark pages reviewed or not reviewed** | `src/api/studio.py:1054` | Seen for all seven roles, and in the browser as a viewer |

### The two halves do not meet

| # | Defect | Where | Evidence |
|---|---|---|---|
| 6 | A new analysis compares against a rule file under `tests/fixtures`, not the live rule store. After a rule changes, the next analysis still compares with the old one | `src/api/config.py:47` | Read |
| 7 | Accepting a change creates no draft | `src/api/decisions.py` | Seen. The screen itself says the live rule is not changed |
| 8 | The draft writer can produce the opposite of the circular. It takes the circular's comparison and keeps the old rule's outcome, so "no collateral up to a limit" becomes "require collateral up to that limit" | `src/rules/writer.py:54`, `:65` | Seen by calling it. Nothing in the product calls it today |
| 9 | A draft made by approving a rulebook change cannot pass a backtest. Its outcome is in a form the evaluator cannot read, and it drops the borrower class condition | `src/api/rulebook.py:94` | Seen: impact blocked and the regression check failed. The change was injected by the probe, because of defect 10 |
| 10 | "Fetch Rulebook" can never find anything. The source is one fixed entry | `src/rulebook/source.py:14`, `src/api/rulebook.py:151` | Seen: zero found |

### Access and sign-in in the web app

| # | Defect | Where | Evidence |
|---|---|---|---|
| 11 | `can('analyst')` is true for every signed-in role | `web/src/auth/AuthContext.tsx:58` | Read. Fixed on `feat/role-flow`, not merged |
| 12 | Pages check only that somebody is signed in. A viewer sees the whole admin screen and learns of a refusal by pressing a button. The API does refuse | `web/src/App.tsx:57` | Seen. Fixed for `/admin` and `/new` on `feat/role-flow` |
| 13 | Opening a protected link while signed out loops on the redirect, and the sign-in form does not appear | `web/src/App.tsx:61` | Seen: over four thousand redirects in two and a half seconds on `/admin`, `/users` and a run page, with no sign-in form shown. Fixed on `feat/role-flow` |
| 14 | The dashboard offers stage buttons to every role | `web/src/scenes/DemoDashboard.tsx:172` | Seen |

### Screens that show less than the truth

| # | Defect | Where | Evidence |
|---|---|---|---|
| 15 | Only the first two pending rulebook updates are shown, whatever the count says | `web/src/scenes/AdminPage.tsx:243` | Read |
| 16 | Unknown monitors are shown as "not available", without the reason the API provides | `web/src/scenes/AdminPage.tsx`, `DemoDashboard.tsx` | Seen |
| 17 | The Gate 2 summary covers one version. A draft nobody has signed does not appear, so signers cannot learn that they are needed | `gate2_summary` in `src/rollout/summary.py` | Seen on `62774c6`; code read again on this commit |

### Records and robustness

| # | Defect | Where | Evidence |
|---|---|---|---|
| 18 | An issue does not record which signed-in person reported it, only the borrower | `create_issue` in `src/api/issues.py`, `src/issues/store.py:117` | Read |
| 19 | If the helper process that classifies uploads dies, it is not replaced. Uploads then fail until the server restarts | `src/api/uploads.py:32` | Seen as a side effect of a faulty probe script, not in normal use |
| 20 | On a busy machine a page can pass its time limit and be skipped. The run continues with that page missing, and the skip is logged | `_run_with_watchdog` in `src/docintel/api.py` | Seen when four test groups ran at once |
| 21 | One test fails instead of being skipped when the embedding service is off. Its neighbours skip | `tests/test_e2e/test_track_b_round3_fixes.py` | Seen |

### Documents, tooling and dead code

| # | Defect | Where |
|---|---|---|
| 22 | `make e2e-live` points to a test file that does not exist | `Makefile:52` |
| 23 | `docs/PROJECT_OVERVIEW.md` describes the rollout phases as designed but not built, lists three stages where there are four, and calls the audit signed | lines 95 and 158, and the phase table |
| 24 | The README covers setup and optical reading and does not mention the web app. The runbook lists three of the seven roles and never mentions loading the starting rules | `README.md`, `docs/ui-prod-runbook.md` |
| 25 | The generated API description and types in `web/` are out of date. They still list an endpoint that was removed | `web/openapi.json`, `web/src/api/schema.d.ts`. Regenerated on `fix/rulebook-actor` |
| 26 | `docs/contracts/REQUESTS.md` section 4 is out of date. It says the regression check passes anything. It now reads the result and fails on regressions | `src/validation/validators.py`, `tests/test_rules/test_v4_regression.py` |
| 27 | The performance test waits for text the live page no longer shows, so it cannot pass | `e2e/perf.spec.ts:79` |
| 28 | Code nothing in the product uses: `src/rules/writer.py`, `src/rules/adapt.py`, `src/docintel/numbers.py`, `src/orchestrator/watchdog.py`, and the retired interface `src/ui/app.py` | Found by name search |

**Finished or partial work outside `main`:** `fix/rulebook-actor` (defect 3), `feat/role-flow` (defects 11 to 13), `feat/a2a`, `feat/policy-cache-and-admin-ui`, `perf/fetch`, `design/redesign-foundations`, `chore/redact-provider-names`, `feat/blind-read-and-deployment-status`, `ingestion/gate-b0`, `ingestion/liteparse`, `setup/akash-s`. Someone should decide on each: merge or close. Except for the first two, their contents were not reviewed here.

## 9. What is left to build

In build order. Each step lists what it depends on. For a screen, this says what the person must be able to see and do. It is not a design.

### Step 0. Make the existing controls safe

Depends on nothing.

1. Merge `fix/rulebook-actor`, then `feat/role-flow`.
2. A held or acknowledged critical issue keeps blocking until it is resolved or rolled back (defect 1). This needs a "resolved" action, which does not exist.
3. The issue's rollback uses the issue's own action (defect 2).
4. Decide defects 4 and 5: may a version be signed before a backtest, and who may mark a page reviewed.
5. Run the tests automatically on every pull request.

### Step 1. Join the two halves

Depends on step 0. Without this, the screens below show a process nobody can start from a circular.

1. **Rule source:** an analysis reads the live rules from the rule store (defect 6).
2. **Accepted change to draft:** fix the draft writer first (defect 8), then let an accepted change open a draft that a person must confirm. It carries the source sentence and the link to the finding.
3. **Lists the API lacks:** all rules with their live version, all drafts, and versions waiting for signatures. All read-only.
4. **Rulebook:** connect a real source or remove the button (defects 9 and 10).

### Step 2. Rule drafts and backtest, for the analyst

Depends on step 1.

- **To draft:** the current rule and the proposed one side by side, the sentence in the circular that requires the change, and the finding it came from.
- **To test:** start a backtest, and learn whether the system could first reproduce past decisions. If it could not, there is no result, and the screen says so.
- **To judge:** how many past decisions change, in which direction, for which kinds of customer, with examples. What blocks the draft, in the API's own words.
- **To continue:** what happens next and who must act. If a version was rejected, who rejected it, why, and a way to revise it.

### Step 3. Signing, for Compliance, Risk and IT

Depends on step 1 (the waiting list) and step 2 (evidence to read).

- **To know they are needed:** the versions waiting for *their* leg, oldest first.
- **To decide responsibly:** old rule, new rule, source sentence, backtest and impact. If there is no backtest, an unmissable "Not backtested yet".
- **To know where it stands:** who has signed, when, and whose signature is missing.
- **To act:** approve, or reject with a reason and where it goes back to. The screen offers only their own leg. The API remains the only enforcer.

### Step 4. Shadow, for Compliance and Admin

Depends on step 2 for a passing backtest. It can be built alongside step 3.

- **To start:** which drafts are ready, and what blocks the others.
- **To judge:** how much has been seen, how much is still needed, how often the candidate disagreed, and which disagreements the backtest did not predict, each with the application behind it.
- **To feed it:** a way to submit demonstration applications. Shadow and the monitors learn nothing without them, and today only the API can send them.

### Step 5. A complete rollout desk, for the admin

Depends on step 0. Better after steps 3 and 4.

- Every rule in rollout, not only one.
- Each monitor with its own reason, and "unknown" shown as unknown.
- Before a rollback: which rule, from which version to which, and who is affected.
- Past issues, and every pending rulebook update.
- A history of each rule: who drafted, tested, signed, moved and rolled back, and whether the chain verifies. This needs a new read-only endpoint.

### Step 6. Work lists and corrections

Depends on step 0.

- **Approver:** every change waiting for them across analyses, with those they may not decide marked and explained.
- **Reviewer:** say that a finding is wrong, say which part, and record the correction. The functions exist (`src/report/findings.py:114`, `:166`) and need an endpoint.
- **Everyone:** a start page that answers "what needs me now" for their role.

### Step 7. Running it for real

Items 1 to 3 depend on nothing and can start now.

1. Build and run the containers once. Until then deployment is unproven.
2. Run one live analysis on the current commit, record the outcome, and write the missing live test.
3. Measure accuracy on circulars nobody on the team has studied.
4. Connect the feed watcher to a schedule and show what arrived.
5. User management, and replacing the profile, policy and rules, without a command line.
6. Let people open the original PDF and take the findings away as a document.

**The shortest path to a complete demonstration in the browser** is step 0, step 1 items 2 and 3, step 2, step 3 and step 4. After that, one circular can go from upload to a rolled-back rule with no direct API call.
