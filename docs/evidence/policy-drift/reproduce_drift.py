"""Reproducible policy-vs-rule drift evidence generator (zero LLM calls).

Usage (from repository root):
    python docs/evidence/policy-drift/reproduce_drift.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.api import vocab  # noqa: E402
from src.checks.c5_diff import NormalisedForm, diff_forms, load_rule_repository  # noqa: E402
from src.contracts.obligation import ThresholdSpec  # noqa: E402


def main() -> None:
    rules_path = REPO_ROOT / "tests" / "fixtures" / "standalone" / "rule_repository.json"
    forms, records = load_rule_repository(rules_path)
    target_id = "RULE-MSE-COLLATERAL-01"
    if target_id not in records:
        target_id = next(iter(records))
    target_rec = records[target_id]
    target_form = forms[target_id]

    # Standalone fixture values:
    # - Circular (RBI MSME Amendment 2026): collateral-free up to INR 20 lakh (2,000,000)
    # - Bank Policy (KVB MSME Policy): collateral-free up to INR 10 lakh (1,000,000)
    # - Live Rule (rule_repository.json): loaded directly via load_rule_repository
    circular = NormalisedForm(
        document_id="RBI-MSME-AMENDMENT-2026",
        subject=target_rec.subject,
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    policy = NormalisedForm(
        document_id="KVB-MSME-POLICY",
        subject=target_rec.subject,
        action="prohibit",
        threshold=ThresholdSpec(value=1000000, unit="INR", comparator="<="),
    )

    with_policy = diff_forms(circular=circular, policy=policy, rule=target_form)
    without_policy = diff_forms(circular=circular, policy=None, rule=target_form)

    payload = {
        "evidence_type": "diff_engine_unit_demonstration",
        "reproducible_command": "python docs/evidence/policy-drift/reproduce_drift.py",
        "rule_source": "tests/fixtures/standalone/rule_repository.json",
        "rule_id": target_rec.rule_id,
        "rule_version": target_rec.version,
        "rule_status": target_rec.status,
        "rule_dsl": target_rec.dsl,
        "comparison_with_policy": with_policy.model_dump(mode="json"),
        "comparison_without_policy": {
            "policy_vs_rule_status": without_policy.policy_vs_rule_status,
            "circular_vs_policy_status": without_policy.circular_vs_policy_status,
            "circular_vs_rule_status": without_policy.circular_vs_rule_status,
            "display_label": vocab.NOT_COMPARED[without_policy.policy_vs_rule_status],
        },
        "note": (
            "Demonstrates real policy-vs-rule drift using the standalone rule repository "
            "and policy threshold fixtures. Live embedding-based retrieval in "
            "scripts/run_pipeline.py reads [embed] from config/models.toml via "
            "_load_embedder_from_config()."
        ),
    }

    out_path = Path(__file__).resolve().parent / "diff_engine_demonstration.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    print(
        f"policy_vs_rule_status={with_policy.policy_vs_rule_status} "
        f"diffs={len(with_policy.policy_vs_rule)}"
    )
    print(
        f"without_policy status={without_policy.policy_vs_rule_status} "
        f"label={vocab.NOT_COMPARED[without_policy.policy_vs_rule_status]!r}"
    )


if __name__ == "__main__":
    main()
