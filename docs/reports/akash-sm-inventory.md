# Codebase Inventory — Akash S M (`feat/rule-core`)

Summary of existing repository files read before extending the system (no existing code was rebuilt).

| File | Key Findings |
|---|---|
| `src/contracts/obligation.py` | `Obligation` (frozen, `extra="forbid"`) carries typed `action`, `subject`, `quote`, and `ThresholdSpec \| None`. `ThresholdSpec.comparator` already allows **9** values (`<`, `<=`, `>`, `>=`, `==`, `!=`, `max`, `min`, `exact`). Extended with `satisfied_by_rule: str \| None = None`. |
| `src/checks/c5_diff.py` | Defines `ComparisonStatus` (6 values: `compared`, `not_compared_missing_circular`, `not_compared_missing_policy`, `not_compared_missing_rule`, `not_compared_missing_both`, `skipped`), `RuleRecord`, `NormalisedForm`, `diff_forms()`, `rule_to_normalised()`, `_extract_dsl_threshold()`, and `load_rule_repository()`. Note: `load_rule_repository()` filters `rec.status.lower() not in ("live", "active", "enabled")`, so `shadow` rules are skipped unless normalized or explicitly handled. |
| `src/agents/a6_gap_analyst.py` | Defines `ChangeIntent` with free-text fields (`current_state`, `required_state`, `direction`) and `executable=False`. Extended with `draft_rule_ref: str \| None = None`; `executable` left untouched. |
| `src/knowledge/loader.py` | Provides `load_policy()`, `load_active_obligations()`, and `extract_policy_forms()`. Reused directly by the pipeline. |
| `src/knowledge/index.py` | Provides `SearchHit`, `_cosine()`, and `HybridIndex` for local policy clause retrieval. |
| `src/knowledge/embed.py` | Provides `LocalModelEmbedder` (sentence-transformers), `LocalServiceEmbedder` (loopback `/api/embed`, 30s timeout), and `DeterministicTestEmbedder`. |
| `src/audit/c6.py` | Provides `AuditEvent` and `AuditLog` (append-only, SHA-256 hash-chained SQLite log; no cryptographic signing). |
| `src/api/auth.py` | Defines `Role = Literal["analyst", "approver", "admin"]`, `ROLE_RANK`, `PasswordFileProvider`, `SessionCtx`, `current_session()`, and `require(role)`. Reused by `src/api/rules.py` (no second auth system built). |
| `tests/fixtures/standalone/rule_repository.json` | Contains 3 live rules (`RULE-MSE-COLLATERAL-01`, `RULE-MSE-PREPAY-01`, `RULE-MSE-TAT-01`). Compound `AND` DSL conditions (e.g. `IF borrower_class == 'MSE' AND facility_amount > 500000 THEN require_collateral = TRUE`), which is why `RuleVersion` extends `RuleRecord` verbatim instead of flattening to a single triple. |

## Gaps Addressed on `feat/rule-core`
- No append-only rule version store existed → added `src/store/rules.py` (`RuleStore`, DB triggers, unique live index, atomic `rule_audit`).
- No `/api/rules` endpoints existed → added `src/api/rules.py`.
- No deterministic writer from `Obligation` → added `src/rules/writer.py` + `src/rules/adapt.py`.
- No pure rule evaluator or V1–V4 validators existed → added `src/rules/evaluate.py` + `src/validation/validators.py`.
- `scripts/run_pipeline.py:154` hardcoded `LocalServiceEmbedder("embedding-model-a")` instead of reading `[embed]` from `config/models.toml` → resolved with `_load_embedder_from_config()`.
