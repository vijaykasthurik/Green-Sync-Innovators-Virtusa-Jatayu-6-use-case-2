# ADR 0003 — Gates Verified at the API Boundary; RuleStore Is a Persistence Layer

**Status:** Accepted  
**Date:** 2026-12-24  
**Author:** Akash S M (`feat/rule-core`)

## Context

`RuleStore.set_status()` and `RuleStore.promote_candidate()` accept a `gates_passed: dict[str, bool]` argument (defaulting to `{}`). Since PR #15 (`e7f35c5`), the API layer (`src/api/rules.py`) computes promotion gates server-side from the real backtest, impact, Gate 2, and shadow services and records `gates_checked` and `gates_source` inside `rule_audit`.

However, callers that import `RuleStore` directly (bypassing the HTTP API) can still pass `gates_passed={...}`. This raised the question of whether `RuleStore` itself should re-verify those gates independently.

## Decision

**Keep gate verification at the API boundary (`src/api/rules.py`) and treat `RuleStore` as an internal persistence layer.**

- `RuleStore` lives under `src/store/` and is intentionally a pure SQLite persistence layer enforcing:
  1. append-only rows via database triggers,
  2. at most one `live` version per rule via unique partial index,
  3. legal state-machine transitions (`IllegalTransition`),
  4. caller role checks (`NotAuthorised`),
  5. `share` bounds (`0..100` or `None`), and
  6. atomic SHA-256 hash-chained `rule_audit` writes inside the same transaction.
- All human-authorised lifecycle actions in production flow through `src/api/rules.py`, which computes gates server-side and passes `gates_passed` plus `gates_source` to `RuleStore`.
- Importing `src/backtest/`, `src/impact/`, `src/gate2/`, and `src/shadow/` directly into `src/store/rules.py` would invert the dependency graph, introduce circular imports, and make isolated unit testing of the persistence layer impossible.

## Consequences

- Any future HTTP endpoint or CLI tool that promotes rules **must** compute gates server-side before calling `RuleStore` (never accept `gates_passed` from a client payload).
- A clear comment sits above `gates_passed` in `src/store/rules.py` documenting this boundary so future readers do not mistake it for an oversight.
