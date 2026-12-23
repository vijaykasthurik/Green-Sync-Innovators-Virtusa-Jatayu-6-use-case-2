# Rollout engine: handover to Akash S M

Branch `feat/rollout-engine`, milestones B1 to B7. It is on `main` through pull request 7. Later commits on the
branch need a new pull request.

**State:** B1 to B7 work on the real rule store and the real issue list.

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

## What still uses a stand-in

Only the issue list, and only in the tests marked `@pytest.mark.stub_dependency`. The real one is covered by
`test_issues_adapter.py`, `test_issue_rollback.py` and the demonstration below.

## Testing it

1. Run the whole demonstration with no stand-ins:
   `pytest tests/test_api/test_lifecycle_api.py -k real_store -rs`
2. By hand: `python -m src.mockbank.seed --actor "<name>"` imports the three production rules. Add
   users with `python -m src.api.users add` for `compliance`, `risk`, `it`, `analyst` and `admin`.
3. Report one low-severity issue. A list that has never recorded anything counts as not set up.
4. Then: create a draft, `POST /api/backtest/{rule}/{version}`, `POST /api/shadow/{rule}/{version}/start`,
   three signatures at `/api/gate2/{rule}/{version}/sign`, at least 200 applications through
   `/api/mockbank/decide` with 50 near the threshold, and `PATCH /api/rollout/{rule}/stage`.
5. To go back: `POST /api/rollout/{rule}/rollback`, or the "roll back" action on the issue.

`GET /api/rollout/{rule}` always shows `available`, `unavailable_reason` and `blocked_by`.

## Known issues and risks

**The false "all clear".** `has_open_critical` says "nothing open" when no issue store is registered,
so the answer alone cannot be trusted. The app now registers one when it starts. The adapter checks for a registered store, an intact
record and a list that matches it. Anything else is UNKNOWN and blocks. If you would rather accept
an empty list as clear, set `EMPTY_MEANS_UNKNOWN = False` in `src/rollout/issues_adapter.py`.
It cannot detect a store registered on the wrong files if that store has issues of its own.

**In other people's code** (details in [REQUESTS.md](../contracts/REQUESTS.md)):

| Risk | Owner |
|---|---|
| The draft writer can produce the opposite of the circular. The impact gate blocks it. | Akash |
| `PATCH /api/rules/.../status` never lets shadow go live, because it looks for the wrong Gate 2 status. It fails safe. | Vijay |
| The issue screen does not send `actor`, so every action on an issue answers 422. | Akash S, Denipal |
| `/api/demo/users` needs no login, so decisions are not connected to it. | Denipal |

**In mine:**

- The minimum time per stage is two minutes, for the demonstration (`MIN_STAGE_WINDOW`).
- Two older rule versions in the history are synthetic and marked so in its manifest.
- The `artifact.json` keys hold one rule version each. If a circular changes two rules, the last one acted on wins.
- No screens were built, and the Docker image was not built.

Test results: [test-report.md](test-report.md). Interfaces: [contracts.md](contracts.md).
