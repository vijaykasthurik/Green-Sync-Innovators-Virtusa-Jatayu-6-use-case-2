# Rollout engine: handover to Akash S M

Branch `feat/rollout-engine`, milestones B1 to B7. `feat/rule-core` is
already on `main`, and this branch contains `main` at `12742fe`.

**State:** B1 to B5 work on the real rule store. B6 is built and tested, but rollout and rollback
stay off until two things land: four methods in the rule store (yours) and the issue list being
registered when the app starts (Denipal's). Both have been tried together in a trial merge, where
the whole demonstration passed with no stand-ins.

## What each part does

- **B1, decision history.** 45,000 decisions over twelve months, made by the real `evaluate()` from
  a fixed seed. `python -m scripts.gen_history --check` proves the file regenerates exactly.
- **B2, backtest.** Replays the recorded decisions first and refuses to score a draft unless every one
  is reproduced. Then reports how many decisions change, which way, and a sample to read.
- **B3, impact.** Says who is affected and blocks a change that is too large or moves decisions both ways.
- **B4, Gate 2.** Compliance, risk and IT each sign once. Nobody can sign two legs, and an admin can sign none.
- **B5, shadow.** Runs the candidate beside the live rule, records every difference, and never returns
  its result. It ends when it has seen enough applications, not after a set time.
- **B6, rollout.** Moves 0, 5, 25, 50, 100 percent, one step at a time, by an admin only. Going up is
  gated. Coming down and rolling back are not.
- **B7, mock bank.** Decides applications with the version each person should get, and returns the rule,
  the version and the regulator's sentence.

## What works today

| On the real parts | Only with stand-ins on this branch |
|---|---|
| History, self-test, backtest, impact, validators | Starting, advancing and rolling back a rollout |
| Gate 2 signatures | Cohort routing during a partial rollout |
| Shadow, and the decisions the mock bank gives | Blocking on an open critical issue |

Tests that use a stand-in carry `@pytest.mark.stub_dependency`. List them with
`pytest -m stub_dependency --collect-only`.

## What has to be merged

1. **Akash:** `patches/rules_store_rollout.patch` ([details](patches/README.md)).
2. **Denipal:** when the app starts, register the store on the same files his API uses:

   ```python
   set_default_store(IssueStore(data_dir / "issues.db", data_dir / "issues_chain.jsonl"))
   ```

3. **`src/api/app.py` will conflict** with Denipal's branch in the import list and the
   `include_router` lines. Keep both sides. Then regenerate the API types: `cd web && npm run gen:api`.

No change to my files is needed.

## Switching it on and testing it

1. Merge the two items above.
2. Run the demonstration with no stand-ins. It is skipped until both are present:
   `pytest tests/test_api/test_lifecycle_api.py -k real_store -rs`
3. By hand: `python -m src.mockbank.seed --actor "<name>"` imports the three production rules. Add
   users with `python -m src.api.users add` for `compliance`, `risk`, `it`, `analyst` and `admin`.
4. Report one low-severity issue. A list that has never recorded anything counts as not set up.
5. Then: create a draft, `POST /api/backtest/{rule}/{version}`, `POST /api/shadow/{rule}/{version}/start`,
   three signatures at `/api/gate2/{rule}/{version}/sign`, at least 200 applications through
   `/api/mockbank/decide` with 50 near the threshold, and `PATCH /api/rollout/{rule}/stage`.

`GET /api/rollout/{rule}` always shows `available`, `unavailable_reason` and `blocked_by`.

## Known issues and risks

**The false "all clear".** `has_open_critical` says "nothing open" when no issue store is registered,
which is the case in the running app today. The adapter checks for a registered store, an intact
record and a list that matches it. Anything else is UNKNOWN and blocks. If you would rather accept
an empty list as clear, set `EMPTY_MEANS_UNKNOWN = False` in `src/rollout/issues_adapter.py`.
It cannot detect a store registered on the wrong files if that store has issues of its own.

**In other people's code, to fix before a real demonstration** (details in
[REQUESTS.md](../contracts/REQUESTS.md)):

| Risk | Owner |
|---|---|
| The draft writer can produce the opposite of the circular. The impact gate blocks it. | Akash |
| `PATCH /api/rules/.../status` accepts `gates_passed` from the caller, so an admin can skip all three signatures. **Nothing on my side stops this.** | Akash |
| The `/api/issues` endpoints need no login. Anyone could acknowledge a critical issue and so clear the rollout gate, or trigger a rollback once `set_rollback_caller` is connected. | Denipal |

**In mine:**

- The minimum time per stage is two minutes, for the demonstration (`MIN_STAGE_WINDOW`).
- After a rollout reaches everyone, the history has no decisions by the new version, so the next
  backtest of that rule is refused until the history is regenerated.
- Two older rule versions in the history are synthetic and marked so in its manifest.
- The `artifact.json` keys for these steps are not filled. Results belong to a rule version, not to a
  run, and are served by the API.
- No screens were built, and the Docker image was not built.

Test results: [test-report.md](test-report.md). Interfaces: [contracts.md](contracts.md).
