# Final test report

- **Branch:** `feat/final-roles-e2e`
- **Commit tested:** `349a297`
- **Date:** 25 December 2026
- **Compared with:** `96d445d`

Three words are used exactly in this report:

- **Ran**: done for this report, on this commit or on a commit that differs from it only as stated.
- **Read**: seen in the code, not exercised.
- **Did not verify**: neither.

Run every command from the root of the repository, after `npm run build` in `web/`. The browser
commands need `NODE_PATH` set to the full path of `web/node_modules`, and `PYTHON` to the interpreter.

## In short

One new circular went from upload to a rolled-back rule. Each step was done in a real
browser wherever a screen for it exists. **Three steps had no screen** and needed a direct API call.

The policy side was **not** tested. The configured embedding service does not run on this machine,
so no bank policy could be compared with the circular or with the live rule. That is two of the
three comparisons.

The run found 15 faults, which are fixed. The worst one: every signer was told that no backtest had been
run, even when one had.

## How the work order was read

| Point | Reading taken |
| --- | --- |
| Comparison and draft writer disagreed | The comparison was wrong. It now uses the writer's proof. A difference that cannot be proven harmless is still reported. |
| Home page of a viewer | A list of checks and rules, with nothing to change. |
| "Every action in `access.json`" | One was missing, marking a page as reviewed. It was added to the file. The API was not changed. |
| Audit over the whole sequence | Only the record of a check could be verified over HTTP. A read-only route was added for the rule, rollout and issue records. |
| Test circular | Made before Part E, because Part E uses it. |
| AI answers in automated tests | Recorded from one real run and replayed, so the tests need no key and send nothing out. `E2E_AI=live` asks the real service. |
| Borrower | A borrower has no account. A member of staff reports for them. |
| Users and existing rules | Created with the operator's own commands before the server starts. |
| One test that needs the embedding service | It used to fail without the service. It is now skipped with its reason, like the others that need it. |

## 1. The circular used

`tests/fixtures/test_circular/test_circular.pdf`: two pages, made by `scripts/make_test_circular.py`.
It says it is a specimen, and its number does not exist.

| Clause | Content | What the system should do |
| --- | --- | --- |
| 1 Background | No duty | Find nothing |
| 2 Collateral | No collateral up to a stated amount | Find it, check the amount, report the conflict with the live collateral rule |
| 3 Acknowledgement | Written acknowledgement within a stated time | Find it |
| 4 Disclosure | Disclose all charges from a stated date | Find it, with the date |
| 5 Review | "The Authority shall review…" | Not treat it as a duty of the bank, but raise it for a person |
| 6 Questions | No duty | Find nothing |

## 2. What the system found

**Ran**, first with the real AI service and then again from the recorded answers.

| Expected | Found |
| --- | --- |
| Three obligations | All three. The one in clause 3 is **listed twice**, because the two readers named the action differently. |
| A quote for each | Yes. Every quote is word for word in the PDF. |
| The amount in clause 2 | Correct, and confirmed by the second, independent number check. |
| The date in clause 4 | Correct as the effective date. The AI **also** read the date as a number of days. The number check disagreed, and the item is marked as disputed. |
| Clause 5 not a duty | Correct. It was set aside and raised as a gap for a person. |

| Comparison | Result |
| --- | --- |
| Circular with live rule | **Ran.** Caught the planted conflict: three differences, one suggested change to the right rule. |
| Circular with bank policy | **Did not run.** Reason below. |
| Bank policy with live rule (drift) | **Did not run.** So whether drift would have caught the planted conflict is **not known**. |

**Why the policy comparisons did not run:** they need an embedding service, and the one the
configuration selects is not installed on this machine. Nothing was put in its place. The screen
says "Not checked" with the reason. The step in the automated test is skipped with the same reason.

The AI answers differ between runs. An earlier run on the same day listed clause 3 once, not twice.

## 3. The full lifecycle

| # | Step | In a browser | Over HTTP |
| --- | --- | --- | --- |
| 1 | An analyst uploads the circular | Ran | Ran |
| 2 | Each obligation is shown with its quote | Ran | Ran |
| 3 | Circular with live rule | Ran | Ran |
| 3 | Both policy comparisons | Did not run | Skipped, reason named |
| 4 | Another approver accepts the change | Ran | Ran |
| 5 | The draft carries the circular's sentence | Ran | Ran |
| 6 | Backtest | Ran | Ran |
| 7 | Compliance, risk and IT each sign, as three people | Ran | Ran |
| 8 | Shadow run starts | **API only** | Ran |
| 8 | Shadow run sees enough traffic | **API only** | Ran |
| 9 | The admin moves the first stage | Ran | Ran |
| 10 | A borrower in that stage applies for a loan | **API only** | Ran |
| 10 | Staff report a critical issue for that borrower | Ran | Ran |
| 11 | The issue blocks the next stage | Ran | Ran |
| 12 | The admin rolls back; the old rule is live again | Ran | Ran |
| 13 | Every audit record verifies | Ran for the check's own record | Ran for all records |

Refusals, **ran** over HTTP: an approver on their own check; the admin on each of the three legs; a
signer on a second leg; a viewer on every action in `access.json`.

    python -m pytest -rs tests/test_e2e/test_lifecycle_over_http.py
    web/node_modules/.bin/playwright test -c e2e/lifecycle/playwright.config.ts --project=chromium

In both runs the waiting time between rollout stages was set to zero.

## 4. Each role's flow

**Ran** in a browser for all seven roles: sign in, first page, every main area, and every control
that `access.json` names. For each role the controls on screen matched what the API allows, and an
area that is not theirs says who it is for. No page requested data that the role was refused.

    web/node_modules/.bin/playwright test -c e2e/playwright.config.ts role-screens role-guard

### Viewer

| Step | Status |
| --- | --- |
| Signs in and lands on a list of checks and rules | Ran |
| Opens a check and its audit trail | Ran |
| Opens the rollout and the users page, read only | Ran |
| Sees whether the rule, rollout and issue records verify | API only |
| Hands over to | Nobody. The flow ends here by design. |

### Compliance

| Step | Status |
| --- | --- |
| Lands on the list of rules waiting for a compliance signature | Ran |
| Reads the change, the circular's sentence, the backtest and who has signed | Ran |
| Signs the compliance leg | Ran |
| Rejects with a reason and a destination | Ran |
| Starts the shadow run (allowed to this role) | API only |
| Hands over to | The other two signers, then the admin |

### Risk

| Step | Status |
| --- | --- |
| Lands on the list, reads the draft, signs the risk leg | Ran |
| Rejects with a reason | **Did not verify** for this role. It is the same screen as for compliance. |
| Hands over to | The other signers, then the admin |

### IT

| Step | Status |
| --- | --- |
| Lands on the list, reads the draft, signs the IT leg | Ran |
| Rejects with a reason | **Did not verify** for this role. It is the same screen as for compliance. |
| Hands over to | The other signers, then the admin |

### Analyst

| Step | Status |
| --- | --- |
| Lands on the overview of the newest check | Ran |
| Uploads a circular and starts the check | Ran |
| Reads obligations, quotes, comparisons and suggested changes | Ran |
| Creates the draft from an accepted change | Ran |
| Runs the backtest | Ran |
| Sees that a draft was rejected, by whom and why | Broken in the walk, then fixed. The fix was tested with a unit test only. |
| Revises a rejected draft | API only. **Did not verify**. |
| Sends loan applications, which is how the shadow run gets traffic | API only |
| Reports an issue for a borrower | Ran |
| Hands over to | An approver, then the three signers |

### Approver

| Step | Status |
| --- | --- |
| Lands on the checks that hold undecided changes | Ran |
| Accepts a change | Ran |
| Rejects a change | **Did not verify** for this circular |
| Is refused on a check they started | Ran over HTTP. The page lists their own checks apart, as read only. |
| Hands over to | An analyst or an approver, who creates the draft |

### Admin

| Step | Status |
| --- | --- |
| Lands on updates, rollout, issues and policies on one page | Ran |
| Starts the shadow run | API only |
| Sees why a stage is blocked | Ran |
| Moves the first stage | Ran |
| Moves the later stages | **Did not verify** for this circular. The rollback came first, as ordered. |
| Sees a critical issue at once, and rolls back | Ran |
| Uploads a bank policy | Upload and withdrawal ran over HTTP. In the browser: **did not verify**. |
| Fetches updates from the rulebook | Not built: no source is connected, and the page says so |
| Creates or disables users | Not built as a screen. It is an operator's command. |
| Hands over to | Nobody. The flow ends here. |

## 5. What broke, and the fix

| # | What was wrong | Fix |
| --- | --- | --- |
| 1 | **Signers were always told that no backtest had been run.** The list asked for a function that does not exist, and the code hid that. | It reads the stored backtest. A backtest that ran without a result is told apart from one never run. |
| 2 | **A signer could not reject a draft from the screen.** The screen sent a destination the API does not know. | The screen offers the API's three destinations. |
| 3 | **The author of a rejected draft saw only "draft, backtest done".** | The drafts page shows who rejected it and why. |
| 4 | The comparison reported gaps that the draft writer had proven were already met. | One proof decides both. |
| 5 | A rule's last edit date was compared as its effective date, which made a false difference. | Only the effective date is compared. |
| 6 | The AI explained the suggested change backwards: the old rule was described as the new one. | It is told which side is which, and gets both texts. The answer recorded after the fix is correct. |
| 7 | A requirement that was not compared always said "it conflicts with a requirement in force", also when the readers had only disagreed. | The reason recorded by the check is shown. |
| 8 | Where nothing was compared, the screen said "0 differences". | It says "Not known", and names why no policy was compared. |
| 9 | The live feed said "Circular, policy and rule compared" when one side was missing. | It names only what was compared. |
| 10 | The mark around a quote sat on another line, because every page was taken to be US Letter. | It uses the size of the page. |
| 11 | Questions to the AI about a disputed obligation held the time of the run, so the same circular was always asked again. | The run is no longer part of the question. |
| 12 | "Roll back" could be pressed when nothing was left to roll back. | It is disabled. |
| 13 | Dashboard messages could show source folders and a team member's name. | Plain reasons only. |
| 14 | Some roles were offered controls that the API refuses. | Each screen offers what `access.json` allows, tested for all seven roles. |
| 15 | Nothing could verify the rule, rollout and issue records over HTTP. | Read-only `GET /api/lifecycle/audit`. |

## 6. Open defects

**Read** means the cause was found in the code; it was not repaired.

| Defect | Where | Effect |
| --- | --- | --- |
| A date is sometimes read as a number of days | The prompt allows it: `src/agents/prompts/a1_extractor.md:18` | The obligation list shows a meaningless number. The number check does flag it. |
| A duty named differently by the two readers is listed twice | `src/orchestrator/machine.py:913` | Clause 3 appears as two obligations |
| A circular whose numbered paragraphs have no bold headings is read as one clause | `src/docintel/segment.py:68` | Seen with the first draft of the test circular |
| Only one regulator's reference format is recognised | `src/docintel/api.py:82` | Other circulars get a name made from the file |
| A suggested change shows only its first difference as "before and after" | `src/agents/a6_gap_analyst.py:123` | The changed amount is only in the explanation and the draft |
| A rollback from the rollout panel leaves the critical issue open | `web/src/scenes/AdminPage.tsx`, rollout panel | The admin must close the issue too. "Roll back" on the issue itself takes care of both (**read**). |
| Some audit events appear as "Technical event" | `src/api/normalise.py:737` | A person cannot tell what happened |
| A signer may sign before a backtest was run | `src/gate2/signatures.py:79` | Vijay's decision, left as it is. The screen warns. |
| The page inspector can show two highlighted controls at once, where the design allows one | Seen by `e2e/colour-cleanup.spec.ts:90` | Fails in CI in both browsers, and only sometimes here |
| One scanned-page result differs on Linux | `tests/test_docintel/test_ocria_engine.py:511` | Fails in CI only. The cause was **not verified**. |
| Three Python tests fail, as they did on `96d445d` | `tests/test_docintel/test_api_and_pack.py:383`, `tests/test_docintel/test_ocr.py:172`, `tests/test_orchestrator/test_stage4_seam.py:25` | All three concern scanned pages. The first two also fail in CI. |

**Not built** (the API can do it, no screen can):

- starting a shadow run: `src/api/lifecycle.py:423`
- sending loan applications: `src/api/lifecycle.py:656`
- revising a rejected draft: `src/api/lifecycle.py:390`

The bank profile, the requirements in force and the decision history behind the backtest are
demonstration data. The "customers affected" a signer sees is therefore not about real customers.

## 7. Test results

**Python**, full suite, compared by test name with `96d445d`:

| | `96d445d` | This branch |
| --- | --- | --- |
| Passed | 618 | 719 |
| Failed | 4 | 3 |
| Skipped | 10 | 12 |

- **No test that passed before fails or is missing now.**
- The three failures are the same three as before. They are listed in section 6.
- The fourth old failure is now skipped: it needs the embedding service.
- The other new skip is the policy comparison in the lifecycle test, for the same reason.
- The suite ran on `19e053c`. After that, the only Python change was one line in the test below.

      python -m pytest -rs

**Browser suite**, Chromium and Firefox, compared by test name:

| | `96d445d` | This branch |
| --- | --- | --- |
| Passed | 103 | 132 |
| Failed | 1 | 0 |
| Skipped | 4 | 4 |

- No test that passed before fails now.
- The one old failure, a colour check in Firefox, passed this time. It is **not fixed**: it fails in CI
  (see below).
- The four skips are the frame-rate test, which runs on request only.

      web/node_modules/.bin/playwright test -c e2e/playwright.config.ts

**Web:** typecheck, lint and build are clean. 106 unit tests pass.

    cd web && npm run typecheck && npm run lint && npm run build && npm test

**CI runs.** `.github/workflows/tests.yml` was tried on a clean Linux machine by pushing to a `ci/`
branch, not yet by a pull request. A failing test does turn it red; its first run was red because of a lint error in this work, which
is fixed.

Last run, on the commit named at the top
([run 51808014747](https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/actions/runs/51808014747)): **red**.

| Job | Result |
| --- | --- |
| Web: typecheck, lint, build, unit tests | Passed |
| Upload to rollback, over HTTP and in Chromium | Passed |
| Lint of the Python code | Passed |
| Python tests | 3 fail. Two are old failures from section 6. One compares a scanned page byte for byte with a result recorded on Windows. |
| Browser tests | 1 fails, in both browsers: the colour check |
| Live AI run | Skipped, with the reason printed |

**Pull requests will stay red until these four tests are repaired.** They were not skipped to make
the run green.

## 8. What was not run, and why

| Not run | Why |
| --- | --- |
| Both policy comparisons | The configured embedding service is not installed on this machine. |
| Later rollout stages for this circular | The ordered sequence rolls back after the first stage. |
| A real wait between rollout stages | It was set to zero, or the run would take days. |
| The lifecycle in Firefox | It ran in Chromium only. The other browser tests ran in both. |
| The full flow with the real AI service | Only the analysis was run live. The later steps used its recorded answers. |
| The live AI job in CI | The repository has no keys as secrets. The job is skipped and says so. |
| Live database migration tests, frame-rate test, optional reader tests | No test database, no graphics card in CI, and no model files here. Each is skipped with its reason. |
| Held-out evaluation sets | Forbidden by the order. None was used or scored. |

## Three questions

### Can one circular go from upload to a rolled-back rule with no direct API call?

**No.** A person must leave the browser at three points:

1. To start the shadow run.
2. To send loan applications through it. In a bank its lending system would do this, but no such
   connection exists.
3. To send the application of a borrower in the first stage. Until then nobody can report an issue
   for that borrower.

The first point is the cheapest to close: the API route and the permission already exist.

### Where does one role hand to another, and can the receiver learn that something is waiting?

Nobody is notified. No message or e-mail is sent. A person finds out by opening a page.

| From | To | Can the receiver see it? |
| --- | --- | --- |
| Analyst: check finished | Approver | **Yes.** It is on the approver's first page. |
| Approver: change accepted | Analyst, who creates the draft | **No.** The analyst has to open that check again. The approver can create the draft instead. |
| Analyst: draft created | Compliance, risk, IT | **Yes.** It is on their first page, also before the backtest. |
| Signer: draft rejected | Analyst | **Partly.** It is on the drafts page, not on the first page. It cannot be revised there. |
| Third signature | Admin, who starts shadow | **No.** The draft leaves the waiting list, and nothing asks for the shadow run. |
| Shadow run has seen enough | Admin | **Yes.** The first stage opens on the admin's first page. |
| Staff: critical issue | Admin | **Yes.** It is at the admin's first page at once, and it blocks the next stage. |
| Admin: rolled back | Analyst, signers | **Partly.** The analyst sees the rollout bar with the old version. No task is made for anyone. |

### Which role has the least complete flow?

**The admin.** The admin's main job is the rollout, and the step that begins it, the shadow run, has
no screen. The admin is also not told when a rule is fully signed.

The analyst is second: a rejected draft cannot be revised in the browser, and an accepted change
does not come back to them.

The viewer has the shortest flow, but nothing in it is missing.
