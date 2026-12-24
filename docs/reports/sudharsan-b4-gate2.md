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
(`tests/test_api/test_lifecycle_api.py::test_roles_and_names_are_enforced`).

`POST .../revise` turns a rejected version into a new draft. It needs an analyst: 401 without a session, 403 for
other roles, 409 if the version was not rejected or was closed for good
(`tests/test_api/test_lifecycle_followups.py`).

## Not verified, and limits

- The bypass described in [gates-passed-finding.md](gates-passed-finding.md) is closed. The rule status endpoint now
  works out the gates itself and refuses results sent by the caller.
- That endpoint compares the Gate 2 status with `approved`, but the status is called `passed`. So it refuses
  shadow to live even when all three have signed. That is safe, and the rollout route is not affected.

**Update, 24 December 2026.** The last point above is out of date, and calling it safe was a mistake: see the correction in
[gates-passed-finding.md](gates-passed-finding.md). The endpoint no longer promotes at all.
