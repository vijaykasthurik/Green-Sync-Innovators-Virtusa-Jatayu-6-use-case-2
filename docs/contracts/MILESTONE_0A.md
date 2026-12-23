# Milestone 0a — Shared Contracts & Signatures

**Owner:** Akash S M  
**Branch:** `feat/rule-core`  
**Status:** **Implemented** (Milestones 0a, 1, 2, 3, and 4 landed on `feat/rule-core`).

## 1. Contract Types (`src/contracts/`)
| Symbol | File | Status |
|---|---|---|
| `RuleStatus` (`draft`, `shadow`, `live`, `retired`) | `src/contracts/rule.py` | implemented |
| `RuleVersion` (frozen, `extra="forbid"`, extends `c5_diff.RuleRecord`) | `src/contracts/rule.py` | implemented |
| `Decision` (frozen, `extra="forbid"`, `outcome: str`; reserved: `"no_match"`, `"indeterminate"`) | `src/contracts/rule.py` | implemented |
| `ValidationResult` (frozen, `extra="forbid"`, `passed: bool \| None`) | `src/contracts/rule.py` | implemented |
| `Obligation.satisfied_by_rule: str \| None = None` | `src/contracts/obligation.py` | implemented |
| `ChangeIntent.draft_rule_ref: str \| None = None` | `src/agents/a6_gap_analyst.py` | implemented |

> `ComparisonStatus` is **not** redefined — import directly from `src/checks/c5_diff.py`.  
> `ThresholdSpec.comparator` already allows all 9 comparators (`<`, `<=`, `>`, `>=`, `==`, `!=`, `max`, `min`, `exact`).

## 2. Audit Action Vocabulary (`src/api/vocab.py`)
Registered in `AUDIT_ACTIONS`:
`rule.draft.created`, `rule.status.changed`, `rule.validated`, `backtest.started`, `backtest.completed`, `backtest.selftest`, `impact.computed`, `gate2.signed`, `gate2.completed`, `shadow.started`, `shadow.completed`, `rollout.advance`, `rollout.rollback`, `rollout.halt`, `rulebook.fetched`, `rulebook.update.approved`, `rulebook.update.rejected`, `issue.reported`, `issue.actioned`.

## 3. Signatures Implemented (Milestones 1–4)
| Symbol | File | Status |
|---|---|---|
| `RuleStore` (`create_draft`, `get_live`, `get_version`, `list_versions`, `set_status`, `verify_audit_chain`, `list_audit`) | `src/store/rules.py` | implemented |
| `IllegalTransition`, `GateBlocked`, `NotAuthorised` | `src/store/rules.py` | implemented |
| `GET/POST /api/rules/{rule_id}...`, `PATCH .../status` | `src/api/rules.py` | implemented |
| `draft_from_change_intent(intent, obligation, parent, ...)` | `src/rules/writer.py` | implemented |
| `to_rule_record(rule)` | `src/rules/adapt.py` | implemented |
| `evaluate(rule, application) -> Decision` | `src/rules/evaluate.py` | implemented |
| `validate_v1_structural`, `validate_v2_provenance`, `validate_v3_conflict`, `validate_v4_regression` | `src/validation/validators.py` | implemented |

## 4. `artifact.json` Keys
Written as empty lists / `None` by `scripts/run_pipeline.py` (Milestone 0a contract); populated by downstream modules:
`rule_versions` (`[]`), `backtest` (`None`), `impact` (`None`), `gate2` (`None`), `shadow` (`None`), `rollout` (`None`), `issues` (`[]`), `rulebook_update` (`None`).

> Both `src/api/schemas.py` (`RunSummary`) and `src/api/readmodels.py` (`art.get(key, default)`) expose all 8 keys as optional/defaulted fields, and `web/openapi.json` + `web/src/api/schema.d.ts` have been regenerated with `npm run gen:api`.

## 5. Milestone 5 — Policy & Drift
| Artifact / Helper | File | Status |
|---|---|---|
| `_load_embedder_from_config()` | `scripts/run_pipeline.py` | implemented |
| Reproducible drift generator | `docs/evidence/policy-drift/reproduce_drift.py` | implemented |
| Drift evidence JSON | `docs/evidence/policy-drift/policy_vs_rule_drift.json` | committed |
| Live local embedding retrieval evidence | `docs/evidence/policy-drift/live_ollama_policy_check.json` | committed |
