# VINCARA OS: who lands where, and what they do next

**Status:** agreed on 25 December 2026, all four recommendations accepted. Step 1 of section 11 is built.
**Checked against:** `main` at `62774c6`, by reading the code and calling the API as all seven roles
on a throwaway copy of the E2E seed data.

The four decisions are in [section 1](#1-decisions).

---

## 1. Decisions

| # | Question | Decision |
|---|---|---|
| D1 | A signer cannot find out what is waiting for them (details below). Add one read-only endpoint, or work around it in the UI? | **Add the endpoint.** This is the one exception to "nothing in `src/` changes". |
| D2 | After an approver accepts a change, no screen turns it into a rule draft or backtests it. Is that screen in scope? | **Yes, as the last screen built.** Without it the browser flow still breaks before signing. |
| D3 | The backend lets **compliance or admin** start a shadow run. Who gets the button? | **Admin only.** Compliance keeps one job: sign. |
| D4 | The role list has to exist somewhere in the frontend, because the session returns only a role name. Where? | **One file, plus a test that calls the real API as each role** and fails if the two disagree. |

### Why D1 matters

- There is no endpoint that lists rule versions. `GET /api/gate2/{rule}/{version}` works only if you
  already know the version.
- The Gate 2 summary on the admin dashboard shows one version only. In the test, a new unsigned draft
  (v9) existed and the summary still showed v8, which was already fully signed. It still showed v8
  after v9 received its first signature.

The workaround is to take rule IDs from the rulebook and check every version of each. It would miss
any rule that is not in the rulebook, so a signer could be told "nothing is waiting" when something
is. That is the wrong failure for a control screen.

Proposed: `GET /api/gate2/waiting`, open to any signed-in user like the other Gate 2 reads. It returns
the draft and shadow versions whose gate is still waiting. It changes no permission.

---

## 2. Rules for the whole product

1. **The API decides.** The UI never grants or refuses anything on its own authority.
2. **The menu shows your job.** Links you cannot use are hidden, not greyed out.
3. **Only action pages are guarded.** Every role may read runs through the API, so a shared link to a
   run opens for everyone. Buttons on it appear only for people who can use them.
4. **`/` is always "my work".** It shows a different home for each role. The logo, Esc, "Back" and
   unknown URLs already lead to `/`, so they all become correct without extra work.
5. **Permission is not a ladder.** An admin outranks a signer but cannot sign. The UI asks "can this
   role sign?", never "is this rank high enough?".

---

## 3. What each role can really do

Results from calling the API as each role. "Yes" means the role check let the request through.

| Action | viewer | compliance | risk | it | analyst | approver | admin |
|---|---|---|---|---|---|---|---|
| Read runs, evidence, dashboard | yes | yes | yes | yes | yes | yes | yes |
| Upload, start or cancel a run | – | – | – | – | yes | yes | yes |
| Report an issue | – | – | – | – | yes | yes | yes |
| Draft or backtest a rule | – | – | – | – | yes | yes | yes |
| Decide a suggested change | – | – | – | – | – | yes¹ | yes¹ |
| Sign Gate 2 | – | own leg | own leg | own leg | – | – | – |
| Start shadow² | – | yes | – | – | – | – | yes |
| Move a rollout, roll back | – | – | – | – | – | – | yes |
| Act on an issue, decide a rulebook update | – | – | – | – | – | – | yes |

¹ Not on a run they started themselves.
² Read from `src/store/rules.py`. The test data had no version ready for shadow. The cancel and
admin-signing entries were also read from the code, not called.

---

## 4. Landing and menu

| Role | `/` shows | Menu |
|---|---|---|
| viewer | Command Center, read-only | Home, Dashboard |
| compliance, risk, it | Waiting for my signature | Home |
| analyst | Command Center, with "Your next step" on top | Home, New analysis, Rule drafts (D2), Users |
| approver | Changes waiting for my decision | Home, New analysis, Dashboard |
| admin | Today's admin screen, at `/admin` | Admin, Dashboard, Users, New analysis |

- The run switcher and ⌘K stay for viewer, analyst, approver and admin. ⌘K follows the same rules as
  the menu, so it stops offering "New analysis" to people who cannot use it.
- Signers have neither. They reach a run only through the evidence link on what they are signing.
- `/design` leaves the menu but stays reachable by URL without signing in.

### Guarded pages

| Page | Who | Everyone else |
|---|---|---|
| `/new` | analyst, approver, admin | refusal screen |
| `/admin` | admin | refusal screen |
| `/sign/:rule/:version` (new) | compliance, risk, it | refusal screen |
| `/drafts` (new, D2) | analyst, approver, admin | refusal screen |
| `/runs/...`, `/dashboard`, `/users` | anyone signed in | – |

On `/dashboard`, the rollout stage buttons become display-only for everyone except admin. On `/users`,
"Report an issue" appears only for people who can report one.

---

## 5. How the work moves between people

```mermaid
flowchart LR
  A1[Analyst<br/>upload, watch, review] --> B[Approver<br/>accept or reject change]
  B -->|accepted| A2[Analyst<br/>draft rule, backtest]
  R[Admin<br/>approve rulebook update] -->|creates draft| A2
  A2 --> D[Admin<br/>start shadow]
  A2 --> S[Compliance, Risk, IT<br/>each sign one leg]
  S -->|rejected| A2
  D --> E[Admin<br/>5, 25, 50, 100%]
  S -->|all three signed| E
  E --> U[Analyst<br/>reports an issue]
  U --> X[Admin<br/>hold or roll back]
```

Signing and shadow can happen in either order. Both must be complete before the first 5%.

**Where it breaks in the browser today:** drafting a rule from an accepted change, backtesting,
starting shadow and signing have no screen.

---

## 6. The journeys

### Signer (compliance, risk, it)

1. **Lands on** a list of versions waiting for *their* leg, oldest first. Versions they have signed
   are listed below, with which legs are still open.
2. **Opens one** and sees, in this order:
   - what changes: the live rule beside the proposed rule
   - why: the exact circular quote and its source
   - what it would do: backtest result, customers affected, looser or stricter
   - who has signed so far
3. **Signs or rejects** the leg that matches their role. The screen names it and offers no choice.
   - Rejecting needs a reason and a destination: back to authoring, back to extraction, or closed.
   - Signatures are permanent, so the button asks for confirmation.
4. **Returns to the list**, with the result confirmed.

If there is no backtest, the screen says "Not backtested yet" beside the sign button. The API accepts
that signature today, so the UI warns but does not block (see section 8).

Empty list: "Nothing is waiting for your signature." If the list cannot load, it says so and never
shows the empty message.

### Approver

1. **Lands on** pending changes from all finished runs, grouped by run.
2. **Opens a change:** before and after, circular quote, link to the page.
3. **Accepts or rejects** with a note, then moves to the next change.

The decision card already exists in the run's Changes tab and is reused. What is missing is the list
across runs. Changes from the approver's own runs sit in a separate group: "Another approver must
decide these."

Accepting does not change any rule, and the screen says so.

### Analyst

"Your next step" shows one main action, the first of these that applies:

1. A run is in progress → **Watch it**
2. A finished run of theirs has unreviewed pages → **Continue review**
3. An approver accepted a change that has no draft → **Draft the rule** (D2)
4. A signer rejected a draft → **Revise it** (D2)
5. Otherwise → **Start an analysis**

After a review, the run page says where the work went: "3 changes are waiting for an approver."

Step 3 depends on drafts recording which change they came from. The `change_intent` field on a rule
version can hold it.

### Admin

The screen stays, but its order follows urgency:

1. Open critical issues, with roll back
2. The rollout in progress: next stage, or the reason it is blocked
3. Versions ready to start shadow (D3)
4. Rulebook updates waiting for a decision

### Viewer

Lands on the Command Center and opens runs, evidence and audit. No action buttons appear.

---

## 7. When someone reaches a page that is not theirs

The URL stays the same, the menu stays visible, and the page says:

> **This area is for admins**
> You are signed in as Asha Analyst (analyst). Admins move rollouts and roll rules back here.
>
> [ Go to my work ]   Sign in as someone else

| Case | What happens |
|---|---|
| Not signed in | Sign-in, then back to the intended page |
| Signed in, page not theirs | The screen above. The page itself is never loaded, so nothing flashes |
| Deep link opened, then signed in with the wrong role | The same screen, not a silent redirect |
| Session still loading | The existing loading state |
| API refuses an action anyway | The API's own sentence, beside the button that was pressed |

---

## 8. Backend points to decide separately

The brief says to report these and not work around them. None is changed or hidden by this proposal.

1. **An admin can record a rulebook decision under another name.** `src/api/rulebook.py`,
   `decide_update`, uses `actor` from the request when it is present, instead of the signed-in user.
   The lifecycle endpoints refuse a mismatched name. *Fixed separately on `fix/rulebook-actor`.*
2. **A viewer can mark pages as reviewed.** `POST /api/studio/runs/{id}/reviews` returned 200 for all
   seven roles. This contradicts "viewer cannot act". The UI will not offer it to viewers or signers,
   but the API still accepts it.
3. **A leg can be signed before any backtest.** Compliance signed an un-backtested draft and got 200.
   A backtest is still required before shadow, so nothing goes live without one, but the signer may
   have signed without that evidence. The screen warns and does not block. Whether the API should
   refuse is Vijay's decision.

---

## 9. Frontend faults to fix along the way

- **`can('analyst')` returns true for every role**, including viewer (`AuthContext.tsx`). Nothing uses
  it yet. It must be replaced before anything does.
- **Rolling back from an issue leaves the issue open.** `AdminPage` calls the rollout endpoint, not
  the issue's own `roll_back` action. In the test, the rollback worked and the issue stayed `open`,
  and an open critical issue blocks promotion.
- **That same button uses the rule shown in the rollout panel**, not the rule on the issue. With more
  than one rule, it could roll back the wrong one. Using the issue's own action fixes both.
- **Only two rulebook updates are ever shown**, even when more are waiting.
- **Opening a protected link while signed out redirected in a loop**, and the sign-in form often never
  appeared. Fixed with step 1.

---

## 10. Corrections to the brief

| The brief says | What the code does |
|---|---|
| The three `require("admin")` endpoints are rollback and rollout control | They are rulebook fetch, rulebook decision and issue action. Rollout and rollback are also admin-only, but checked in `src/rollout/service.py` |
| The approver's screen does not exist | Deciding works in the Changes tab. The list across runs is missing |
| Compliance only signs | It may also start shadow and retire a draft |
| The seed creates an account for every role | There is no viewer. Version 8 is also fully signed, so signers would see an empty list |

---

## 11. Build order and proof

1. Access file, its API test, guarded routes and the refusal screen
2. Role homes and menu, including ⌘K
3. Waiting endpoint (D1), then the signing screen
4. Approver's list
5. Admin reordering, shadow button and the faults in section 9
6. Rule drafts and backtest (D2)
7. Visual work

**Test data** (`e2e/seed_api_data.py`): add a viewer, and a backtested draft with no signatures.

**One existing test changed.** `users-issues-rollout.spec.ts` signed in as an analyst and then opened
`/admin`, which this design refuses. It now reports the issue as the analyst, then signs in as admin.
Other specs expect to land on `/` after sign-in, and still will.

**Done when**, for each of the seven roles:

- sign-in lands on the home in section 4, and the menu matches it exactly
- every page guarded against that role shows the refusal screen
- the role's main task can be finished from `/` without typing a URL

**And the controls still hold:**

- an analyst's rollback gets 403, and no rollback button was shown
- a second signature by the same person is refused
- the compliance leg refuses risk, it and admin
