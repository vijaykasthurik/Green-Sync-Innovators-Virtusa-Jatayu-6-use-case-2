# Decision history

Synthetic data. No real customer or application appears in it.
Regenerate with `python -m scripts.gen_history`; check without writing with `--check`.

| | |
|---|---|
| Seed | `20260701` |
| Rows | 45,000 |
| Applications | 15,000 |
| Distinct customers | 3,915 |
| First decision | 2025-07-01T00:06:18Z |
| Last decision | 2026-06-30T23:58:42Z |
| Rows that could not be decided | 0 |
| SHA-256 of the uncompressed rows | `783d7c0daa68ddf8b7dbb38e26db5231d60f0a3330b21e9dbf21e34f135c2e0b` |
| Decided by | `evaluate()` in `src/rules/evaluate.py` (the shared one, no stand-in) |

## Near-threshold share

Rows whose amount is within 20 percent either side of the threshold live that day.

| Rule | Rows | Near threshold | Share |
|---|---|---|---|
| RULE-MSE-COLLATERAL-01 | 15,000 | 4,154 | 27.7% |
| RULE-MSE-PREPAY-01 | 15,000 | 330 | 2.2% |
| RULE-MSE-TAT-01 | 15,000 | 3,008 | 20.1% |

## Versions and where they changed

Versions marked synthetic were written for this history: the rule repository records
the date the rule changed, but not what it said before.

| Rule | Version | Live from | Rows | Origin | Rule text |
|---|---|---|---|---|---|
| RULE-MSE-COLLATERAL-01 | 7 | 2025-07-01 | 15,000 | rule repository | `IF borrower_class == 'MSE' AND facility_amount > 500000 THEN require_collateral = TRUE` |
| RULE-MSE-PREPAY-01 | 2 | 2025-07-01 | 7,704 | synthetic | `IF borrower_class == 'MSE' AND purpose == 'business' AND facility_amount <= 5000000 THEN prepayment_charge_pct = 0` |
| RULE-MSE-PREPAY-01 | 3 | 2026-01-05 | 7,296 | rule repository | `IF borrower_class == 'MSE' AND purpose == 'business' THEN prepayment_charge_pct = 0` |
| RULE-MSE-TAT-01 | 1 | 2025-07-01 | 2,051 | synthetic | `IF borrower_class == 'MSE' AND facility_amount <= 1000000 THEN sanction_sla_days = 14` |
| RULE-MSE-TAT-01 | 2 | 2025-08-19 | 12,949 | rule repository | `IF borrower_class == 'MSE' AND facility_amount <= 2500000 THEN sanction_sla_days = 14` |
