# Milestone 0a — Shared Contracts & Signatures

**Owner:** Akash S M  
**Branch:** `feat/rule-core`  
**Status:** Published (shapes declared; Milestone 1–5 implement bodies).

## 1. Contract Types (`src/contracts/`)
| Symbol | File | Status |
|---|---|---|
| `RuleStatus` (`draft`, `shadow`, `live`, `retired`) | `src/contracts/rule.py` | declared |
| `RuleVersion` (frozen, `extra="forbid"`, extends `c5_diff.RuleRecord`) | `src/contracts/rule.py` | declared |
| `Decision` (frozen, `extra="forbid"`) | `src/contracts/rule.py` | declared |
| `ValidationResult` (frozen, `extra="forbid"`, `passed: bool \| None`) | `src/contracts/rule.py` | declared |
| `Obligation.satisfied_by_rule: str \| None = None` | `src/contracts/obligation.py` | declared |
| `ChangeIntent.draft_rule_ref: str \| None = None` | `src/agents/a6_gap_analyst.py` | declared |

> `ComparisonStatus` is **not** redefined — import directly from `src/checks/c5_diff.py`.  
> `ThresholdSpec.comparator` already allows all 9 comparators (`<`, `<=`, `>`, `>=`, `==`, `!=`, `max`, `min`, `exact`).

## 2. Audit Action Vocabulary (`src/api/vocab.py`)
Registered in `AUDIT_ACTIONS`:
`rule.draft.created`, `rule.status.changed`, `rule.validated`, `backtest.started`, `backtest.completed`, `backtest.selftest`, `impact.computed`, `gate2.signed`, `gate2.completed`, `shadow.started`, `shadow.completed`, `rollout.advance`, `rollout.rollback`, `rollout.halt`, `rulebook.fetched`, `rulebook.update.approved`, `rulebook.update.rejected`, `issue.reported`, `issue.actioned`.

## 3. Stubbed Signatures (importable, bodies raise `NotImplementedError`)
| Symbol | File | Status |
|---|---|---|
| `RuleStore` (`create_draft`, `get_live`, `get_version`, `list_versions`, `set_status`) | `src/store/rules.py` | declared |
| `IllegalTransition`, `GateBlocked`, `NotAuthorised` | `src/store/rules.py` | declared |
| `evaluate(rule, application) -> Decision` | `src/rules/evaluate.py` | declared |

## 4. `artifact.json` Keys (Reserved)
`rule_versions`, `backtest`, `impact`, `gate2`, `shadow`, `rollout`, `issues`, `rulebook_update`.
