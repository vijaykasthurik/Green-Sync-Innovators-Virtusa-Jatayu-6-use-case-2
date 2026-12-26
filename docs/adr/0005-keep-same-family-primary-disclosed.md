# ADR 0005 — Keep Current `config/models.toml` Chains and Disclose Same-Family A1/A2

**Status:** Superseded (see dated update below)  
**Date:** 2026-12-24  
**Author:** Akash S M (`feat/blind-read-and-deployment-status`)

## Context

`src/agents/client.py:772` computes `a1_a2_same_family` and `a3_a4_same_family` at runtime from the resolved model families actually used in a run. When `a1` and `a2` share a family, line `797` sets `agreement_implies_independent_confirmation = False` and Command Center displays the independence caveat honestly.

We tested whether pointing `slots.a2` and `slots.a4` solely at the second provider chain could make the blind second read genuinely cross-family without degrading output quality.

## Experiment

1. **Reachability probe (4 configured fallback entries):**
   - `slots.a2` fallback (`service-b` / `model-57c4db`): HTTP 200 in `1.48s` (reasoning response).
   - `slots.a4` fallback (`poolside` / `model-a8dc8c`): HTTP 200 in `6.33s`.
   - Two other fallback entries in `config/models.toml`: one timed out (`ReadTimeout`, `25.33s`) and one returned HTTP `404` for this account.

2. **End-to-end comparison on `tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf` (6 clauses, same profile and rule repository):**

| Metric | Baseline (`run-20261224T114219Z`) | Cross-family A2/A4 (`run-20261224T120741Z`) |
| --- | --- | --- |
| `a1` resolved family / alias | `service-a` / `model-6e9339` | `service-a` / `model-6e9339` (cache hit) |
| `a2` resolved family / alias | `service-a` / `model-6e9339` | `service-b` / `model-57c4db` (live) |
| `a3` resolved family / alias | `service-a` / `model-6e9339` | `service-a` / `model-6e9339` (cache hit) |
| `a4` resolved family / alias | `poolside`, `service-a` (`fallback=True`) | `poolside` / `model-a8dc8c` (live, `fallback=False`) |
| `a1_a2_same_family` | `True` | **`False`** |
| `a3_a4_same_family` | `True` | **`False`** |
| `agreement_implies_independent_confirmation` | `False` | `True` |
| `independence_note` | Single-family caveat | `None` |
| `audit_verified` | `True` (`98` events) | `True` (`103` events) |
| `http_429_count` / `quarantined` / `rejected_quotes` | `0` / `0` / `0` | `0` / `0` / `0` |
| A2 obligations extracted (clauses `a`–`d`) | **5** (`a`: 2, `b`: 1, `c`: 1, `d`: 1) | **4** (`a`: 1, `b`: 1, `c`: 1, `d`: 1) |
| Total `findings` / `escalations` | `6` / `3` | `5` / `1` |

3. **Clause-by-clause A2 quality comparison:**
   - **Clause `a` (2 sentences / 2 obligations):** Baseline A2 extracted both obligations (MSE ₹20 lakh collateral prohibition **and** PMEGP/KVIC ₹20 lakh collateral-free loans). Cross-family A2 **missed the PMEGP/KVIC obligation entirely** (1 of 2 extracted). On the obligation it did extract, cross-family A2 captured the `condition` field better (`loans up to ₹20 lakh extended to units in the MSE sector` vs baseline `None`). Because A1 still extracted the PMEGP/KVIC obligation (`F-003`), it remained in `findings`, but A2 failed to independently verify it.
   - **Clause `b`:** Both extracted 1 identical obligation (`permit`, `INR <= 2500000`, `effective_date=2026-02-09`).
   - **Clause `c`:** Both extracted 1 obligation with the same quote; cross-family A2 returned `effective_date=None` vs baseline `2026-04-01`.
   - **Clause `d`:** Both extracted 1 identical obligation (`permit`, voluntary gold/silver collateral, `effective_date=2026-04-01`).

   *(Note on finding count: the baseline run had 6 findings because A1 labeled the PMEGP/KVIC sentence `require` (`F-003`) while baseline A2 labeled the same sentence `permit` (`F-004`).)*

## Decision

**Revert `config/models.toml` to the existing primary chains and keep the same-family limitation disclosed.**

## Reasoning

1. **Cross-family independence works mechanically, but A2 recall dropped:** Removing the primary chain on `slots.a2` genuinely flipped `a1_a2_same_family` and `a3_a4_same_family` to `False` with zero fallbacks and a verified audit chain. However, A2 dropped an entire obligation on clause `a` (the PMEGP/KVIC ₹20 lakh collateral-free loan obligation) and lost `effective_date` on clause `c`. A second reader that is different but misses an obligation is not an upgrade.
2. **Existing honesty safeguard already holds:** Keeping the default `config/models.toml` preserves `a1_a2_same_family = True` and `agreement_implies_independent_confirmation = False`, so the system never claims independent cross-family confirmation when it did not occur.
3. **Reliability:** Pinning `slots.a2` and `slots.a4` to a single second-provider entry removes the 4-key rotation fallback, while the other two configured fallback models failed reachability (`ReadTimeout` and HTTP `404`).

## Revisit When

Re-evaluate once a second independent provider/model is confirmed reachable, reliable, and matches or exceeds baseline A2 recall (extracting both obligations in clause `a` and preserving `effective_date` on clause `c`) on the same circular fixture.

---

## Superseded — 2026-12-27 (Cross-Family Cloud Chains Live)

The decision above no longer describes the running system. When the primary chains moved to the cloud provider (`config/models.toml`, PR #44 / #56), both paired slots were assigned to **distinct model families**:

| Slot | Model Identifier | Family |
| --- | --- | --- |
| `a1` | `openai.gpt-oss-120b` | `openai` |
| `a2` | `qwen.qwen3-next-80b-a3b-instruct` | `qwen` |
| `a3` | `mistral.mistral-large-3-675b-instruct` | `mistral` |
| `a4` | `minimax.minimax-m2.5` | `minimax` |

### Runtime Evidence (`r-60067ef40d84dfda` / `run-20261226T193039Z`)
- `a1_a2_same_family`: **`false`** (`['openai']` vs `['qwen']`)
- `a3_a4_same_family`: **`false`** (`['mistral']` vs `['minimax']`)
- `independence_note`: **`null`** (no single-family caveat triggered)
- `family_guard_blocked_count`: **`0`**
- `agreement_implies_independent_confirmation`: not persisted as a top-level field in `artifact.json`; computed in `src/agents/client.py:986` as `not a1_a2_same_family`, which evaluates to **`True`** for this configuration.
- `build_independence_note()` (`src/agents/client.py:811-817`) returns: *"Extractor/Verifier and Advocate/Challenger resolved to distinct families. Cross-family separation is active for this run."*

### Recall Status (Honest Note)
- **Recall was NOT re-measured** on the `rbi_msme_amendment_2026.pdf` fixture or the held-out set for this cloud configuration.
- The original 2026-12-24 decision was made because a cross-family trial missed an obligation (PMEGP/KVIC on clause `a`) and lost `effective_date` on clause `c`. Whether that recall gap recurs on `qwen.qwen3-next-80b-a3b-instruct` is **untested** and should be checked before claiming the recall concern is closed.
