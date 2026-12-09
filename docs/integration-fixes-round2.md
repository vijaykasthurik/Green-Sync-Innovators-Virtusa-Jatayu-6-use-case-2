# Integration Fixes Round 2 Report — Verification, Rule Hardening & Live Probes

**Branch:** `integration/fix-round-2` (branched from `integration/provider-chain` @ `f8f20c0`)  
**Work Order:** `FIX_provider_chain_round2.md`  
**Prompts Modified:** **`0`** (`git diff --name-only src/agents/prompts/` is empty)  
**Action Enum:** Unchanged — strictly `require`, `prohibit`, `permit`, `report`, `disclose` (zero automatic verb mapping)  
**Held-Out Evaluation (`rbi_pdf_v2`):** Scored **once** on final frozen configuration (`heldout-pdf-v2-20261209T054651Z`, `use_cache=False`, `mode="live_typhoon"`)  

> [!IMPORTANT]
> **Independence & Maker-Checker Honesty Notice (`a1_a2_same_family: true`, `a3_a4_same_family: true`)**  
> OpenTyphoon serves one chat model (`typhoon-v2.5-30b-a3b-instruct`). `a1`/`a2` maker-checker and `a3`/`a4` debate run on the same model family. Independent verification is reduced to prompt-level separation only.
>
> **Maker-Checker Delta Caveat (`agreement_implies_independent_confirmation: false`)**  
> Because `a1` and `a2` share `typhoon-v2.5-30b-a3b-instruct`, agreement between them reflects prompt-level consistency on one model family, not independent verification. The rise in `rbi_pdf_v2` `verified_only` recall (`0.0714` on NIM -> `0.2857` on Typhoon) is attributed to same-model consistency rather than a verification quality improvement.

---

## 1. Fix A — Out-of-Enum Verbs Produced by Typhoon Across All Five Documents

Under Fix A (`src/agents/a1_extractor.py`, `src/agents/a2_verifier.py`, `src/orchestrator/machine.py`, `src/knowledge/loader.py`), `A1Extractor`, `A2BlindVerifier`, and `extract_policy_forms` parse an untyped `_RawExtractionEnvelope(obligations: list[Any])`, validate items one by one via `validate_extraction_items()`, retain valid sibling obligations, and quarantine invalid items into `QuarantinedObligation` (emitting `Escalation(kind="schema")` + `AuditEvent(action="quarantine_obligation")`). `AllObligationsInvalidError` raises only when `parsed.obligations` is non-empty and **zero** items validate.

### 1.1 Round 2 Live Quarantine Captures (`storage/runs/quarantined_verbs_summary.json`)

Across Round 2 live Typhoon runs (`fix_r2_c0_r1_r4.json`, `fix_r2_c1_r1_r4.json`, `fix_r2_c2_r1_r4.json`, `fix_r2_r5_msme_md.json`, and `seed_probe_run1.json`), Fix A captured **`52` quarantined extractions** (`a1`: `31`, `a2`: `18`, `policy`: `3`) spanning **`40` unique out-of-enum verbs/phrases**. (`fix_r2_c0_r2_ucb.json`, `fix_r2_r3_scanned.json`, and `held_out_eval_run.json` recorded `0` quarantined items in their final runs.)

| # | `raw_action` | Agent(s) | Run File(s) | Exact Clause ID(s) |
|---|---|---|---|---|
| 1 | `achieve` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |
| 2 | `adhere` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::preamble::d` |
| 3 | `adopt` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 4 | `adopt committee approach` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 5 | `advise` | `a1` | `R1` (`fix_r2_c1_r1_r4.json`, `seed_probe_run1.json`), `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-the-amendment-directions-modify-the::a`, `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::a` |
| 6 | `assess` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i` |
| 7 | `be guided by` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |
| 8 | `conduct` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 9 | `constitute` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 10 | `continue` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 11 | `coordinate` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 12 | `create` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i` |
| 13 | `decide` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 14 | `enable` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i` |
| 15 | `encourage` | `policy` | `R4` (`fix_r2_c0_r1_r4.json`, `fix_r2_c1_r1_r4.json`, `fix_r2_c2_r1_r4.json`) | `KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::e` |
| 16 | `ensure` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i` |
| 17 | `evaluate` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::v` |
| 18 | `fix` | `a1`, `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i--2` |
| 19 | `follow` *(×2)* | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--2` |
| 20 | `give wide publicity` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::b--2` |
| 21 | `guide` | `a1`, `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` (`a1`), `::6-committees-on-flow-of-credit-to-mse-sector` (`a2`) |
| 22 | `identify` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 23 | `identify incipient stress` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 24 | `initiate proceedings` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 25 | `limit` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i--2` |
| 26 | `monitor` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--4` |
| 27 | `not prohibit` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::d` |
| 28 | `promote` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i` |
| 29 | `put in place` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::a--2` |
| 30 | `put in place structured mechanism` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 31 | `refer` | `a1`, `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements::i--2` |
| 32 | `register` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |
| 33 | `review` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::v`, `::5-institutional-arrangements` |
| 34 | `set up` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 35 | `take` | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3`, `::5-institutional-arrangements::i` |
| 36 | `take decisions within timelines` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3` |
| 37 | `train` *(×2)* | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::5-institutional-arrangements` |
| 38 | `treat` *(×2)* | `a1` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |
| 39 | `treated as` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |
| 40 | `treated at par with` | `a2` | `R5` (`fix_r2_r5_msme_md.json`) | `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises` |

### 1.2 Earlier Pre-Fix-A Halts Recorded Across `R3`, `R4`, and `R5`

For completeness alongside Round 2's live quarantine log (`docs/provider-chain.md` §6 & §8):
- **`R3` (`provider_r3_scanned.json`):** `'advise'` halted `A1` on `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::a` (in Round 2's `fix_r2_r3_scanned.json`, `3::a` and `3::b` OCR quotes failed C1 `fragment_not_groundable` and `A1` did not emit `'advise'`, so `quar_doc=[]`).
- **`R5` (`provider_r5_msme_md.json`):** `'identify'` and `'implement'` halted `A1` in pre-Fix-A runs.
- **`R4` (KVB Part B bring-up probes):** `'forward'`, `'examine'`, `'refer'`, `'convene'`, `'deal with'` (recorded in `docs/provider-chain.md` §8; not re-extracted in `R1+R4` because `R4` uses `HybridIndex` keyword/semantic candidate selection targeting Part A clauses).
- **`R2` (`rbi_ucb_credit_facilities_2026.pdf`):** `0` out-of-enum verbs observed across all runs (`c0`, `c1`, `c2`).

*Decision implication for the enum question:* Over 30 of the 40 strings (`"put in place structured mechanism"`, `"give wide publicity"`, `"treated at par with"`, `"adopt committee approach"`, `"be guided by"`) are unrestricted clause verbs/VP copies emitted by `A1`/`A2` rather than canonical deontic categories, while a recurring soft-directive subset (`advise`, `encourage`, `guide`, `follow`, `recommend`) reflects non-mandatory RBI advisory phrasing. Extending `ActionKind` to open verbs would break `action_differs` comparison in C5; quarantine keeps neighbouring obligations flowing safely while surfacing schema rejections explicitly.

---

## 2. `R3` and `R5` Post-Fix-A Pipeline Runs (`C3_RETRY_CEILING = 0`, `--no-cache`)

Both documents halted with `blocked=True, findings=0` pre-Fix-A; both now run end to end through Layer 6.

| Metric | `R3` Scanned (`fix_r2_r3_scanned.json`) | `R5` Master Direction (`fix_r2_r5_msme_md.json`) |
|---|---|---|
| **Trace ID / Elapsed / Calls / 429s** | `run-20261209T053912Z` / `23.12 s` / `10` / `0` | `run-20261209T054015Z` / `361.20 s` / `124` / `0` |
| **Clauses in Registry** | `8` | `26` |
| **Quarantined Out-of-Enum Items** | `0` | **`47`** (`a1`: `29`, `a2`: `18`) |
| **C1 Quote Rejections** | `5` (`fragment_not_groundable` on `3::a` & `3::b`) | `4` (`quote_not_present_in_source` on `4::i--3`, `4::i--4`, `5-inst` ×2) |
| **Obligations (`verified` / `disputed` / total findings)** | `0` / `2` / **`2`** (`F-001` `3::c`, `F-002` `3::d`) | `8` / `36` / **`44`** |
| **Disputed L4 Rulings (`applies` / `does_not_apply` / `cannot_determine`)** | `1` / `0` / `1` | `29` / `5` / `2` |
| **L5 Comparisons Executed / Change Intents** | `F-002` (`applies`) entered L5 -> `not_compared_missing_policy / not_compared_missing_rule` (`0` intents) | All `8` verified + `29` `applies` disputed (`37` total) entered L5 -> `F-004` (`4::a`) & `F-005` (`4::b`) matched `RULE-MSE-COLLATERAL-01` (`2` intents total); remaining `35` kept `not_compared_missing_policy / not_compared_missing_rule` (no `--policy-pdf`) |
| **Escalations Raised** | `7` | `65` (`schema` + `disagreement` + `ambiguous` + `coverage` + `low_confidence`) |
| **Coverage (`with_ob` / `missing` / `partial`)** | `2` / `3` (`3::a`, `3::b`, `4`) / `0` | `15` / `7` / **`2`** (`::2-micro...` `1/3`, `::4-...::i--3` `1/4`) |
| **SQLite `AuditLog` (`audit_verified`)** | `True` (`68` events incl. `TrackA: 34`) | `True` (`712` events incl. `TrackA: 72`, `A3: 36`, `A4: 36`, `A5: 72`, `A6: 74`) |

---

## 3. Fix B — Layer 4 `applies` Disputed Obligations Admitted to Layer 5

Before Fix B, every L3-disputed obligation received `diff = skipped / skipped / skipped` (`0` intents) even after `A5` ruled `applies`. In `src/orchestrator/pipeline.py`, shared `_run_layer5_core()` now executes Layer 5 (`policy_index`, `check_conflicts`, `resolve_rule_for_obligation`, `diff_forms`, `A6GapAnalyst`, `compute_risk_score`) whenever `A5` rules `applies` (subject to `C4` applicability `!= FALSE` and the `failed_pages` gate), keeping `requires_review=True` and `can_auto_pass=False` on `Finding` and `human_review_required=True` on every emitted `ChangeIntent`. `does_not_apply` closes cleanly (`skipped`, `0` intents); `cannot_determine` stays out of Layer 5 and raises `Escalation(kind="ambiguous", check_failed="A5")`.

| Document (`c0`, `--no-cache`) | Disputed Total | `A5=applies` Reaching L5 | `does_not_apply` Closed | `cannot_determine` Escalated | What L5 Comparisons Found |
|---|---|---|---|---|---|
| **`R1+R4`** (`fix_r2_c0_r1_r4.json`) | `6` | **`4`** (`F-001, F-003, F-004, F-006`) | `1` (`F-002`, `skipped`) | `1` (`F-005`, `skipped`) | **`F-001` (`3::a` `prohibit`):** `KVB::9::c` & `RULE-MSE-COLLATERAL-01` -> **`compared / compared / compared`**, `is_drift=True`, **`3` `ChangeIntent`s** (`policy_redraft`, `rule_change`, `policy_vs_rule_drift`, `human_review_required=True`, `can_auto_pass=False`). **`F-003` (`3::a` `require`), `F-004` (`3::a` `permit`), `F-006` (`3::d` `permit`):** `compared / not_compared_missing_rule / not_compared_missing_rule`, **`1` `policy_redraft` intent each** -> **`6` total intents** (up from `0`). |
| **`R2`** (`fix_r2_c0_r2_ucb.json`) | `7` | `4` reached C4 -> `0` past C4 (`C4=FALSE`) | `1` | `2` | C4 rejected inapplicable UCB circular for SCB KVB before L5 comparisons -> all `10` findings closed as `skipped`, `0` intents. |
| **`R3`** (`fix_r2_r3_scanned.json`) | `2` | **`1`** (`F-002` `3::d`) | `0` | `1` (`F-001`) | `F-002` entered `_run_layer5_core()` cleanly -> `not_compared_missing_policy / not_compared_missing_rule / not_compared_missing_both`, `requires_review=True`, `can_auto_pass=False`, `0` intents. |
| **`R5`** (`fix_r2_r5_msme_md.json`) | `36` | **`29`** | `5` | `2` | All `29` `applies` disputed items reached L5 (`not_compared_missing_policy / not_compared_missing_rule / not_compared_missing_both`, vs `skipped` previously) alongside the `8` verified obligations (`F-004`/`F-005` matched `RULE-MSE-COLLATERAL-01`, `1` intent each). |

Across the four final `c0` runs, **`38` disputed `applies` obligations** passed through `Layer4: disputed_obligation_admitted_l5` (`34` executed full L5 diff comparisons, `4` UCB items stopped cleanly at `C4=FALSE`).

---

## 4. Fix C — Empirical `C3_RETRY_CEILING` Measurement (`0` vs `1` vs `2`)

Measured on identical Round 2 code and prompts (`typhoon-v2.5-30b-a3b-instruct`, `--no-cache`, zero cached hits) using `--retry-ceiling`:

| Document | Ceiling | Trace ID | Calls | Elapsed (`s`) | Verified | Disputed | Findings | `C3` Outcomes Across Attempts (`agreed / a1 / a2`) | Quarantined |
|---|---|---|---|---|---|---|---|---|---|
| **`R1+R4`** | **`0`** | `run-20261209T052243Z` | `33` | `79.00` | `0` | `6` | `6` | `attempt 0: disagree (0 / 3 / 5)` | `policy: ['encourage']` |
| **`R1+R4`** | **`1`** | `run-20261209T052558Z` | `36` | `91.90` | `0` | `5` | `5` | `attempt 0: disagree (0 / 3 / 5)`; `attempt 1: disagree (0 / 2 / 5)` | `a1: ['advise']`, `policy: ['encourage']` |
| **`R1+R4`** | **`2`** | `run-20261209T052934Z` | `44` | `120.79` | `0` | `6` | `6` | `attempt 0: (0 / 3 / 5)`; `attempt 1: (0 / 3 / 5)`; `attempt 2: (0 / 3 / 5)` | `policy: ['encourage']` |
| **`R2`** | **`0`** | `run-20261209T053154Z` | `29` | `77.89` | `3` | `7` | `10` | `attempt 0: disagree (3 / 10 / 10)` | `—` |
| **`R2`** | **`1`** | `run-20261209T053320Z` | `46` | `125.61` | `2` | `10` | `12` | `attempt 0: disagree (0 / 11 / 10)`; `attempt 1: disagree (2 / 11 / 10)` | `—` |
| **`R2`** | **`2`** | `run-20261209T053532Z` | `63` | `167.07` | `0` | `13` | `13` | `attempt 0: (0 / 10 / 11)`; `attempt 1: (0 / 11 / 11)`; `attempt 2: (0 / 11 / 11)` | `—` |

**Conclusion:** Document-level C3 agreement on Typhoon retry attempts was **`0/6` (`0%`)** across `c=1` and `c=2`. Raising ceiling from `0` to `2` failed to increase verified obligations (`R1+R4`: `0 -> 0 -> 0`; `R2`: `3 -> 2 -> 0`) while increasing LLM calls by **`+33%`** (`33 -> 44`) on `R1+R4` and **`+117%`** (`29 -> 63`) on `R2`, and wall-clock time by **`+53%`** and **`+114%`**. Keeping **`C3_RETRY_CEILING = 0`** in `src/orchestrator/machine.py` is empirically justified.

---

## 5. Rule Matching Hardening (§4.1) — Before vs After

`src/checks/c5_diff.py` hardened `resolve_rule_for_obligation` with `_rule_match_tokens()` and `_clean_rule_subject()`: collapsing `collateral-free` -> single `"collateral"` concept (stopping `['collateral', 'free']` double-counting), stripping generic modifiers (`_GENERIC_RULE_MODIFIERS` including `"sanction"`, `"free"`, `"loans"`, `"units"`), enforcing segment compatibility (`_RULE_SEGMENT_TOKENS` e.g. `mse` vs `ucb`/`gold`/`silver`/`deposit`), removing `"sanction"` from the turnaround-time keywords (`"turnaround"`, `"tat"` only), adding C3-style specific-subject guards (`s_sim < 0.45 and s_tok < 0.25`), and requiring `len(substantive_overlap) >= 2`.

| Case / Obligation | Pre-Fix Result (`63fe8a3` / `f8f20c0`) | Post-Fix Result (`integration/fix-round-2`) | Status |
|---|---|---|---|
| **`R2::c-credit-facilities-against-deposits::ii`** (FD prohibition `'sanction'`) | **False match:** `RULE-MSE-TAT-01` via single token `['sanction']` (`R2 F-004` & `rbi_pdf_v2` `v2[4]`) | **`unmatched`** in both live `fix_r2_c0_r2_ucb.json` and direct `resolve_rule_for_obligation` check (`fd-check`) | **Fixed** |
| **`KVB::part-a::9::d` / `R5::4::d` Gold & Silver voluntary pledge** (`'collateral'`, `'free'`) | **False match:** `RULE-MSE-COLLATERAL-01` via `['collateral', 'free']` (`R1+R4 F-006` pre-Fix) | **`unmatched`** in direct `resolve_rule_for_obligation` check (`gs-check`), zero matches on `R5::4::d` (`F-006` in `R1+R4` diffed policy `9::d` only; rule status `not_compared_missing_rule`) | **Fixed** |
| **Held-out `rbi_pdf_v2` (`12` disputed + `4` verified = `16` items)** | `v2[4]` falsely matched `RULE-MSE-TAT-01` | **`[]` (`0` false matches)** across all `16` obligations | **Fixed** |
| **Genuine MSE collateral (`R1::3::a`, `R5::4::a`, `R5::4::b`)** | Matched `RULE-MSE-COLLATERAL-01` (`['collateral', 'security']` / `['collateral', 'requirement']`) | Matched **`RULE-MSE-COLLATERAL-01`** cleanly (`R1 F-001`, `R5 F-004`, `R5 F-005`) | **Preserved** |
| **Limitation:** **`R5::4::i` (`"14 working days"`) & `R5::4::i--4` (`"sanction time norms"`)** vs `RULE-MSE-TAT-01` (`<= 30 days`) | `—` | Still **`unmatched`** cleanly (`"14 working days"` lacks `"turnaround"`/`"tat"`, and `"sanction time"` alone is blocked rather than false-matched onto UCB FDs) | Known narrow recall bound |

---

## 6. Coverage Detector Hardening (§4.2) — Partial Misses & Parent Lead-In Inheritance

`src/checks/c3_coverage.py` added `_count_enumerated_items()`, `_resolve_parent_lead_in()`, and `clauses_partial_coverage` / `partial_flagged_clauses` on `CoverageReport`:

1. **`R5` (`fix_r2_r5_msme_md.json`) partial-miss flags now raised (`2` clauses):**
   - `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::2-micro-small-and-medium-enterprises`: **`coverage_status="partial"`** (`enumerated_item_count=3`, `extracted_obligation_count=1`, because `29` non-enum verbs in neighboring clauses / subsets dropped 2 items).
   - `RBI-MSME-MASTER-DIRECTION-2026-ccc5c07c::4-common-guidelines-instructions-for-lending::i--3`: **`coverage_status="partial"`** (`enumerated_item_count=4`, `extracted_obligation_count=1`).
2. **Parent lead-in inheritance in live runs:**
   - Verified in **`R2`** (`fix_r2_c0_r2_ucb.json`): `RBI-UCB-CREDIT-FACILITIES-2026-1acf465a::3-the-amendment-directions-modifies-the::i` (`0` obligations) was flagged `missing` by inheriting `"shall"` from parent `::3-the-amendment-directions-modifies-the`.
   - Verified in **`R5`** (`fix_r2_r5_msme_md.json`): `preamble::b`, `preamble::a--2`, `preamble::b--2`, `preamble::c`, `preamble::d`, `4-common-guidelines-instructions-for-lending::i--2` (`items=2, extracted=0`), and `6-committees-on-flow-of-credit-to-mse-sector` flagged cleanly (`7` `missing` total).
3. **Is `R5::2-micro-small-and-medium-enterprises::i` visible?**
   - **Mechanism verified (`test_fix_round2.py::test_coverage_parent_lead_in_and_partial_miss_detection`):** When `::2-micro-small-and-medium-enterprises::i` contains `"i) 20 per cent... ii) 10 per cent... iii) 60 per cent..."` with zero modal keywords of its own and yields `0` or `1/3` obligations, `_resolve_parent_lead_in()` inherits `"are advised to"` from `::2-micro-small-and-medium-enterprises` and `_count_enumerated_items()` counts `3`, flagging `missing` (at `0`) or `partial` (at `1`/`2`).
   - **Live `fix_r2_r5_msme_md.json` observation:** `A1`/`A2` extracted all **`3/3`** growth-target obligations (`F-001` `20%`, `F-002` `10%`, `F-003` `60%`) inside `::2-...::i` in this run, so `::2-...::i` legitimately had zero miss (`clauses_with_obligations` counted it clean), while parent `::2-micro-small-and-medium-enterprises` itself was flagged `partial` (`1/3`).

---

## 7. Operational Hardening (§4.3–§4.7), Live Probes & Frozen Held-Out Score

### 7.1 Forced Failover Results Per Slot (§4.6 — `storage/runs/failover_probe.json`, `12/12` Passed)

Injected HTTP `401` (`PROBE_INVALID_KEY`) via `LLMClient.complete` on live OpenTyphoon & NVIDIA NIM endpoints, one slot at a time:

| Slot | Configured Primary | Scenario 1: Primary Blocked -> Backup Typhoon (`attempt_count=2`) | Scenario 2: All 4 Typhoon Keys Blocked -> NIM Last Fallback (`attempt_count=5`) |
|---|---|---|---|
| `a1` | `typhoon/typhoon-1/...` | `typhoon/typhoon-3/typhoon-v2.5-30b-a3b-instruct` (`585.74 ms`) | `nim/nim/minimaxai/minimax-m3.1-flash` (`6958.78 ms`) |
| `a2` | `typhoon/typhoon-2/...` | `typhoon/typhoon-4/typhoon-v2.5-30b-a3b-instruct` (`605.67 ms`) | `nim/nim/nvidia/nemotron-3.5-super-vl-120b-a12b` (`1465.48 ms`) |
| `a3` | `typhoon/typhoon-3/...` | `typhoon/typhoon-1/typhoon-v2.5-30b-a3b-instruct` (`651.31 ms`) | `nim/nim/minimaxai/minimax-m3.1-flash` (`2818.82 ms`) |
| `a4` | `typhoon/typhoon-4/...` | `typhoon/typhoon-2/typhoon-v2.5-30b-a3b-instruct` (`605.23 ms`) | `nim/nim/poolside/laguna-xs-2.1` (`392.68 ms`) |
| `a5` | `typhoon/typhoon-1/...` | `typhoon/typhoon-2/typhoon-v2.5-30b-a3b-instruct` (`549.28 ms`) | `nim/nim/nvidia/nemotron-3-ultra-550b-a55b` (`4483.91 ms`) |
| `mid` | `typhoon/typhoon-2/...` | `typhoon/typhoon-1/typhoon-v2.5-30b-a3b-instruct` (`600.03 ms`) | `nim/nim/minimaxai/minimax-m3.1-flash` (`951.23 ms`) |

Every call recorded `used_fallback=True` and non-empty `fallback_reason` (`"typhoon-<k>/typhoon-v2.5-30b-a3b-instruct failed (HTTP 401): Error code: 401"`).

### 7.2 Live `seed=42` Determinism Check (§4.7)

Added optional `seed: int | None = None` on `LLMClient.__init__` and `--seed` / `--no-cache` / `--retry-ceiling` on `scripts/run_pipeline.py`, then ran `rbi_msme_amendment_2026.pdf` twice cold (`--seed 42 --no-cache`, `temperature=0.0`):
- **OpenTyphoon API acceptance:** `seed=42` is accepted HTTP `200` (no HTTP `400`).
- **Does `seed` change anything / enforce determinism?** **No.**
  - **`seed_probe_run1.json` (`run-20261209T051553Z`, `49.33 s`, `19` calls):** `findings = 5`, `escalations = 3`, **`quarantined = [('a1', '...::3-...::a', 'advise')]`**.
  - **`seed_probe_run2.json` (`run-20261209T051733Z`, `57.02 s`, `22` calls):** `findings = 6`, `escalations = 5`, **`quarantined = []`** (emitted `'require'` on PMEGP instead of `'advise'`).

### 7.3 Metadata, Unified SQLite Audit Trail & Provenance (§4.3–§4.5)

- **Dynamic metadata (§4.3):** All Round 2 artifacts report `"mode": "live_typhoon"`, runtime-resolved `model_ids`, and dynamic retry text (`"on initial pass (retry ceiling 0)"` vs hardcoded `"after 2 retries"`).
- **Unified `trace_id` audit trail (§4.4):** Added `track_a_audit_context(audit_log, trace_id)` (`src/docintel/api.py`, preserving exact 2-arg `process_document(pdf_path, doc_type)` signature), unified policy extraction under the same `trace_id` (`src/knowledge/loader.py`), and wired `audit_log` into `A3Advocate`, `A4Challenger`, and `A6GapAnalyst`. Per-run SQLite counts match JSON `audit_event_count` identically with `audit_verified = True`:
  - `R1+R4` (`run-20261209T052243Z.db`): **`242`** events (`TrackA: 136`, `POLICY_EXTRACT: 1`, `A1: 1`, `A2: 1`, `A3: 6`, `A4: 6`, `A5: 12`, `A6: 8`, `C1: 28`, `C2: 4`, `C3: 1`, `C3_coverage: 1`, `C4: 6`, `C5: 12`, `Gate: 6`, `Layer4: 11`, `Layer6: 1`, `Orchestrator: 1`). Distinct `TrackA` actions: `load`, `measure`, `merge`, `ocr`, `ocr_region_check`, `ocr_routing`, `preprocess`, `process_document`, `review_flag`, `route`, `segment`, `strip_headers`.
  - `R2`: **`120`** events (`TrackA: 24`, `A3: 7`, `A4: 7`, `A5: 14`, ...).
  - `R3`: **`68`** events (`TrackA: 34`, `A3: 2`, `A4: 2`, `A5: 4`, `A6: 2`, ...).
  - `R5`: **`712`** events (`TrackA: 72`, `A1: 30`, `A2: 19`, `A3: 36`, `A4: 36`, `A5: 72`, `A6: 74`, ...).
- **Self-contained provenance artifacts (§4.5):** `TrackBRunResult` and `scripts/run_pipeline.py` JSON outputs now serialize `registry_full_text`, `clauses` (`char_start`, `char_end`, `heading_path`, `fragments`), `context_packs`, `disagreed_clauses`, `dispute_details` (`a1_versions`, `a2_versions`, `field_conflicts`, `retry_history`), `quarantined_obligations`, and per-finding `char_start`, `char_end`, `decision_1`, `decision_2`, `requires_review`, `can_auto_pass`, `a5_ruling`, `debate`, and `l3_dispute_detail`.

### 7.4 Frozen `rbi_pdf_v2` One-Shot Score (`heldout-pdf-v2-20261209T054651Z`)

Run once after all code changes were frozen (`use_cache=False`, `mode="live_typhoon"`, `typhoon-1`: `3` calls `med 10,216.08 ms`, `typhoon-2`: `3` calls `med 2,895.61 ms`, `0` 429s, `0` fallbacks, `quarantined=[]`, `rejected_quotes=[]`, `coverage: 0 missing / 0 partial`, `audit_verified=True`):

| Subset | Precision | Recall | F1 | `threshold_exact_match` | Counts (`TP / FP / FN`) |
|---|---|---|---|---|---|
| **`verified_only`** *(caveat: same model family)* | `1.0000` | `0.2857` | `0.4444` | `0.1667` (`1/6`, `1.0` on matched) | `4 / 0 / 10` (`4` predictions vs `14` gold) |
| **`verified_plus_disputed`** | `0.7500` | `0.8571` | `0.8000` | `0.3333` (`2/6`, `0.4` on matched) | `12 / 4 / 2` (`16` predictions vs `14` gold; `disputed_count=12`) |

### 7.5 Final Full Test Suite (`task-5887`, After Last Code Edit)

- **`ruff check src/ scripts/ tests/test_agents/test_fix_round2.py`:** Passed (`0` errors). *(Running `ruff check src/ scripts/ tests/` repo-wide reports `9` pre-existing lint warnings in unmodified `tests/test_docintel/test_events_and_inspector.py` and `tests/test_e2e/test_track_b_standalone_fixes.py`.)*
- **`pytest tests/ -v --tb=short --basetemp=storage\.pytest_tmp_r2_final`:** **`321 passed, 4 failed`** in **`918.28 s` (`0:15:18`)** (`0` Track B failures; all `9` new Round 2 regression tests in [test_fix_round2.py](file:///D:/Virtusa/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/tests/test_agents/test_fix_round2.py) pass):
  1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` (unmodified Track A baseline)
  2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` (unmodified Track A baseline)
  3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` (unmodified Track A baseline)
  4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` (unmodified Track A baseline)

---

## 8. What Is Still Not Demonstrated

1. **Unforced mid-pipeline provider failover under natural exhaustion:** Forced HTTP `401` failover was verified per slot via `failover_probe.json`, and `FamilyGuard` fallback-collision blocking was verified in `tests/test_agents/test_provider_chain.py`; an organic mid-run Typhoon exhaustion forcing live NIM fallback (and exercising `FamilyGuard` live during a `PipelineMachine` document run) did not occur naturally.
2. **161-page Master Direction (`rbi_prepayment_charges.pdf`) under 4-key Typhoon + Fix A/B:** The Round 2 sweep covered `R1..R5` and `rbi_pdf_v2`; `Prepay161p` was outside the Round 2 run budget.
3. **True independent maker-checker / advocate-challenger verification:** Every agent slot (`a1..a6`, `mid`) runs on `typhoon-v2.5-30b-a3b-instruct` by default unless configured with a second genuinely distinct frontier model family.
4. **Reproducible compliance runs under `temperature=0.0` + `seed=42`:** Demonstrated explicitly that OpenTyphoon ignores `seed=42` for determinism (`seed_probe_run1.json` vs `run2.json`).
5. **Rule-repository breadth beyond the 3 seeded MSE rules:** Fix B opened Layer 5 to `29` `R5` disputed obligations and Fix 4.1 stopped false links, yet `R5`'s `"14 working days"` TAT clause (`4::i`) and `"sanction time norms"` monitoring (`4::i--4`) remained `unmatched` against `RULE-MSE-TAT-01` because the rule keywords/repository lack explicit wording alignment.

---

## 9. Single Result Least Confident Is Correct

Our lowest confidence sits with **relying on OpenTyphoon's server-side non-deterministic single-model output (`seed=42, temp=0.0`) after Fix A quarantines items and Fix B promotes `A5=applies` disputes into `policy_redraft` intents** — illustrated across three connected Round 2 observations:
1. Even with `seed=42, temperature=0.0`, identical cold runs of `R1` diverged (`seed_probe_run1.json`: `5` findings + `'advise'` quarantined on PMEGP vs `seed_probe_run2.json`: `6` findings + `'require'`), while `R5` had `47` quarantined out-of-enum extractions (`29` A1 + `18` A2) that survive as `Escalation(kind="schema")` gaps requiring human read-through rather than clean obligations;
2. With `C3_RETRY_CEILING=0` and all agents on `typhoon-v2.5-30b-a3b-instruct`, disagreements like `F-004` (`3::a` PMEGP, `subject='Banks'`, `action='permit'`) and `F-006` (`3::d` deletion, `subject='Banks'`, `action='permit'`) in `fix_r2_c0_r1_r4.json` received high-confidence `A5` `applies` (`0.95`) rulings and emitted `policy_redraft` change intents (saying policy prohibits lending to PMEGP or gold/silver) despite `subject='Banks'` losing clause specificity — mitigated only because `requires_review=True`, `can_auto_pass=False`, and `human_review_required=True` block autonomous action;
3. Conversely, the prior `['sanction']` (`RULE-MSE-TAT-01` on `R2` FD) and `['collateral', 'free']` (`RULE-MSE-COLLATERAL-01` on Gold/Silver) false positives are now cleanly `unmatched`, though genuine TAT sub-clauses like `R5::4::i` (`14 working days`) still wait on explicit rule-keyword curation rather than risky single-token matching.
