# Policy vs. Live Rule Drift Evidence

This folder separates **real end-to-end pipeline evidence** from **local retrieval verification** and **deterministic diff-engine unit demonstrations**:

| File | `evidence_type` | What it proves |
|---|---|---|
| `real_run_drift.json` | `real_pipeline_run_policy_vs_rule_drift` | **Real end-to-end pipeline run** (`trace_id=run-20261223T171158Z`, `audit_verified=true`) across `rbi_msme_amendment_2026.pdf`, `kvb_msme_policy.pdf`, and `rule_repository.json`. Found **2 real `policy_vs_rule` drifts** (`compared`, 4 diffs each), `2` `not_compared_missing_rule`, and `2` `skipped`. |
| `live_ollama_policy_check.json` | `live_local_embedder_policy_retrieval` | Real local embedding retrieval against all 117 clauses of `kvb_msme_policy.pdf`, matching `RULE-MSE-COLLATERAL-01` to page 9 (`9-concessions-to-msmes::c/f/d`) in 49.87s. |
| `diff_engine_demonstration.json` | `diff_engine_unit_demonstration` | Renamed from `policy_vs_rule_drift.json`. Deterministic unit demonstration of `c5_diff.diff_forms()` using the real `rule_repository.json` rule with hand-supplied circular/policy `NormalisedForm` objects, plus the absent-policy (`not_compared_missing_policy`) check. |

## Regenerate the unit demonstration

```bash
python docs/evidence/policy-drift/reproduce_drift.py
```

## Real pipeline command

```bash
python -m scripts.run_pipeline \
  tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf \
  --profile tests/fixtures/standalone/bank_profile.json \
  --policy-pdf tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf \
  --rules tests/fixtures/standalone/rule_repository.json \
  --out docs/evidence/policy-drift/real_run_artifact.json
```

> `real_run_artifact.json` is not committed (large full run artifact); the extracted drift summary is committed as `real_run_drift.json`.
