# Inventory: what was read before building (Sudharsan E)

| File | What it does, and how this branch uses it |
|---|---|
| `src/checks/c5_diff.py` | Compares circular, policy and rule. Holds the only DSL parser. `_extract_dsl_parts` and `_extract_dsl_threshold` are reused; no second parser was written. |
| `src/orchestrator/escalation.py` | `Escalation` and `EvidenceBundle` describe a doubtful extraction (clause, page, both readers' answers). Not reused: a shadow difference has none of those fields. |
| `src/audit/c6.py` | Append-only, hash-chained SQLite audit log. `append` commits, so `Ledger` extends the class to write a record and its event in one transaction. |
| `src/report/store.py` | Stores one pipeline run as JSON. Lifecycle results belong to a rule version, not a run, so they are kept in the ledger. |
| `src/api/jobs.py`, `worker.py` | One worker process per pipeline run. Not needed here: a backtest of 15,000 rows takes seconds. |
| `src/api/auth.py` | Had analyst, approver, admin; any other role silently became analyst. The Gate 2 roles were added. |
| `src/contracts/rule.py`, `src/rules/evaluate.py`, `src/store/rules.py` | Akash S M's `feat/rule-core`, used unchanged. |
