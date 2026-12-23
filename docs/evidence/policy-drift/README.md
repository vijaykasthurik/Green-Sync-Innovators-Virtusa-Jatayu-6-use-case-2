# Policy vs. Live Rule Drift Evidence

This folder contains a reproducible proof of the **policy-vs-live-rule** drift comparison (`src/checks/c5_diff.py:diff_forms`) and its absent-policy honesty behavior (`not_compared_missing_policy`).

## Reproduce

```bash
python docs/evidence/policy-drift/reproduce_drift.py
```

This regenerates `policy_vs_rule_drift.json` deterministically from `tests/fixtures/standalone/rule_repository.json` with zero external API calls.

## What `policy_vs_rule_drift.json` proves

1. **Drift detected (`compared`):** `policy_vs_rule` compares the bank policy (`KVB-MSME-POLICY`) against the live rule (`RULE-MSE-COLLATERAL-01` from `rule_repository.json`) and records every concrete field mismatch (action and threshold).
2. **Absent policy (`not_compared_missing_policy`):** When `policy=None`, `diff_forms` returns `not_compared_missing_policy` and `src/api/vocab.py:NOT_COMPARED` maps it to `"Not checked — no bank policy was included"` — never `"aligned"` or `"no drift"`.

## Local embedder configuration note

`scripts/run_pipeline.py` previously hardcoded `OllamaLocalEmbedder("bge-m3")` instead of reading `[embed]` from `config/models.toml`. It now calls `_load_embedder_from_config()`, keeping `config/models.toml` unchanged and honoring the declared local embedding model.
