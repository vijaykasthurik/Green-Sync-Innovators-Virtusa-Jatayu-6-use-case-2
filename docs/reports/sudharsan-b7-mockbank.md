# B7: Mock bank

**State: done**, on the real rule store, including sending borrowers to the old or new version during a rollout.

Files: `src/mockbank/app.py`, `src/mockbank/seed.py`. API: `POST /api/mockbank/decide` and
`GET /api/mockbank/user/{user_id}/current`.

## Verified

In `tests/test_mockbank/test_app.py`:

| Claim | Test |
|---|---|
| The answer carries the rule and version, and the quote or a note that none is recorded | `test_a_decision_carries_rule_version_and_quote_or_says_there_is_none` |
| The bank, the shadow and the backtest share one `evaluate()` | `test_the_bank_and_the_shadow_use_the_shared_evaluate` |
| "No live rule" and "no application" are different answers | `test_no_live_version_and_no_application_are_different_answers` |
| Importing the current rules can be repeated, and the audit admits that no gates ran | `test_import_is_repeatable_and_the_audit_admits_no_gates_ran` |

Routing by cohort, and an answer that carries a real source quote, on the real rule store and issue list:
`tests/test_api/test_lifecycle_api.py::test_the_demonstration_with_the_real_store_and_issue_list`.

## Not verified, and limits

- The three imported rules have no recorded source sentence, so their answers say that there is none.
- The import marks the gates as passed, because those rules were live before this system. The audit says
  the gates were not run.
- No screen was built. The `web/` folder belongs to others.

**Update, 24 December 2026.** The import no longer marks any gate as passed. The audit entry is `rule.imported`, and it
lists all seven gates as not run. A decision also says whether its own record and its shadow record were saved.
