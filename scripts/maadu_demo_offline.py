"""Offline end-to-end Track B demo runner using synthetic fixtures and warm cache."""

from pathlib import Path

from src.audit.c6 import AuditLog
from src.checks.c4_applicability import Predicate, evaluate
from src.checks.c5_diff import NormalisedForm, diff_forms, obligation_to_normalised
from src.contracts.obligation import Obligation, ThresholdSpec
from src.knowledge.profile import synthetic_kvb_profile
from src.report.findings import assemble_findings, record_decision_1, record_decision_2
from tests.fixtures import load_registry


def run_offline_demo(db_path: Path | None = None) -> dict:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    profile = synthetic_kvb_profile()
    audit = AuditLog(db_path=db_path or ":memory:")

    ob = Obligation(
        obligation_id="demo-ob-1",
        document_id=reg.document_id,
        clause_id=reg.clauses[0].clause_id,
        quote=reg.clauses[0].text,
        subject="MSE floating rate term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    pred = Predicate(expression="borrower_class == 'MSE'", fields=["borrower_class"])
    app = evaluate(pred, profile)

    policy_form = NormalisedForm(
        subject="MSE floating rate term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    rule_form = NormalisedForm(
        subject="MSE floating rate term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    diff = diff_forms(obligation_to_normalised(ob), policy_form, rule_form)
    findings = assemble_findings(
        [{"obligation": ob, "diff": diff, "predicate": pred, "applicability": app}],
        reg,
    )
    record_decision_1(
        findings[0], accepted=True, actor="human:compliance", audit_log=audit, trace_id="demo"
    )
    record_decision_2(
        findings[0], authorised=True, actor="human:compliance", audit_log=audit, trace_id="demo"
    )
    ok = audit.verify_chain()
    audit.close()
    return {
        "findings": len(findings),
        "has_drift": findings[0].is_drift,
        "risk_score": findings[0].risk_score,
        "audit_verified": ok,
    }


if __name__ == "__main__":
    print(run_offline_demo())
