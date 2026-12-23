# B4: Gate 2, three signatures

**State: done**, on the real rule store.

File: `src/gate2/signatures.py`. API: `GET /api/gate2/{rule_id}/{version}` and `POST .../sign`.

## Verified

In `tests/test_gate2/test_signatures.py`, on the real rule store:

| Claim | Test |
|---|---|
| All three legs are required | `test_all_three_legs_are_required` |
| An admin cannot satisfy the gate | `test_an_admin_cannot_satisfy_the_gate` |
| One person cannot sign two legs, even after a change of role. The database refuses it too. | `test_one_person_cannot_sign_two_legs_even_after_a_role_change` |
| A rejection closes the gate, and a revision is a new version | `test_a_rejection_closes_the_gate_and_a_revision_is_a_new_version` |
| Signatures are audited with names | `test_signatures_are_audited_with_names_and_the_chain_verifies` |
| A failed audit leaves no signature | `test_a_failed_audit_leaves_no_signature` |

The API answers 403 for the wrong role and 409 for a second leg
(`tests/test_api/test_lifecycle_api.py::test_roles_and_names_are_enforced`). That test runs on the stand-in store.

## Not verified, and limits

- **The signatures can be bypassed.** `PATCH /api/rules/{rule_id}/versions/{n}/status` accepts gate results
  from the caller. It is not in this branch's code. See [gates-passed-finding.md](gates-passed-finding.md).
- `revise_rejected` has no API route. The work order does not list one. An analyst can create the next
  version through `/api/rules`, but that route does not check whether the rejection was final.
