# ADR 0004 — Stages 10, 11, and 12 Remain API-Only for This Demo

**Status:** Accepted  
**Date:** 2026-12-24  
**Author:** Akash S M (`feat/rollout-e2e-and-ui`)

## Context

Our workflow spans 16 stages from circular intake to live monitoring and rollback. Stages 10 (**Gate 2 signatures**), 11 (**shadow start**), and 12 (**backtest run**) are fully implemented and tested in the backend (`src/api/lifecycle.py`, `src/gate2/`, `src/shadow/`, `src/backtest/`), but **have no dedicated UI screens** in `web/`.

A user cannot take a circular from intake to a live rule using only the browser screens today. We had to decide whether to build three new authoring/signing screens now or keep those three steps API-only and narrate them openly.

## Decision

**Keep stages 10, 11, and 12 API-only for this demo and narrate them openly.**

## Reasoning

1. **Risk vs. value:** Adding three new multi-role, CSRF-protected, audit-coupled screens (`Gate 2` 3-leg signoff, `Backtest` self-test + replay view, `Shadow` comparison runner) risks introducing untested UI defects and visual clutter right before review.
2. **Honesty over facade:** The backend endpoints are real, tested, and enforce every rule server-side:
   - `POST /api/backtest/{rule_id}/{version}`
   - `POST /api/gate2/{rule_id}/{version}/sign` (`compliance`, `risk`, `it`)
   - `POST /api/shadow/{rule_id}/{version}/start`
   The `Admin` screen already displays the live Gate 2 signature state and blocked rollout gates returned by `GET /api/admin/dashboard`.
3. **Clear roadmap:** Narrating those three steps openly via the real API preserves the principle *"Never report a capability the system does not have"* and clearly frames the three missing UI screens as post-demo frontend work.

## Disclosure Note for Team / Vijay

Every agent slot in `config/models.toml` currently resolves to the same model family on the primary provider chain, so the blind second read (A2) is less independent across families than the architecture describes. This is recorded honestly in run artefacts and flagged explicitly here for Vijay before mentor Q&A.
