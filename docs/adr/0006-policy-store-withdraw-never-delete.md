# ADR 0006 — Bank Policies Are Withdrawn, Never Hard-Deleted

**Status:** Accepted; delete behaviour amended 2026-12-27 (see Amendment)  
**Date:** 2026-12-25  
**Author:** Akash S M (`feat/policy-cache-and-admin-ui`)

## Context

Bank policies are stored by SHA-256 content hash in `PolicyStore` (`src/knowledge/policy_store.py`) and managed by admins through `/api/admin/policies`. Past compliance runs record the exact `policy_sha256` they compared against in `job.json` and `artifact.json`.

We had to decide what happens when an admin removes a stored bank policy: hard-delete the files and row, refuse deletion for referenced policies, or mark the policy withdrawn while retaining its bytes and parsed snapshot.

## Decision

1. **Refuse hard-deletion (`409 Conflict`) for any policy referenced by past runs.**
2. **Mark policies `withdrawn` instead of deleting bytes, parsed clauses, or the SQLite index.** Both `DELETE /api/admin/policies/{sha256}` (when unreferenced) and `POST /api/admin/policies/{sha256}/withdraw` set `status = "withdrawn"` and keep the immutable directory `<policy_store>/<sha256>/` intact on disk.
3. **Never silently fall back to the test fixture** once any policy has been stored in `PolicyStore`. If the active policy is withdrawn and no replacement is active, new runs report `"not compared, no policy"`.

## Reasoning

- **Audit trail integrity:** Deleting a policy that a historical comparison relied on makes it impossible to verify what clauses or offsets produced the reported drift. Retaining the immutable SHA-256 snapshot preserves reproducibility indefinitely.
- **Immutability for past runs:** Uploading a new policy version marks the previous active version `superseded` (never overwritten) and never re-points an old run at the newer policy.
- **Honest absence state:** Returning `not compared, no policy` when all stored policies are withdrawn prevents a withdrawn policy or test fixture from silently masquerading as the bank's live policy.

## Amendment — 2026-12-27: delete deletes

Decision 2 no longer applies to `DELETE`. An unreferenced policy that is deleted loses its row,
PDF, parsed clauses and index; a `policy_deleted` entry in the action log records its name,
version, hash, who and when. `withdraw` is unchanged. Decision 1 stands: a policy that past runs
compared against is still refused with `409` and can only be withdrawn.
