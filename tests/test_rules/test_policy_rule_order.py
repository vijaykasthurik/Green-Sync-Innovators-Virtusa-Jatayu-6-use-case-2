"""A rule formed from the bank's policy must never hide the bank's own rule."""

import json

import pytest

from src.checks.c5_diff import load_rule_repository, resolve_rule_for_obligation
from src.contracts.obligation import Obligation, ThresholdSpec

CLAUSE = "POLICY::2::a"
OWN = "RULE-MSE-COLLATERAL-01"
COPY = {
    "rule_id": "RULE-KVB-MSME-COLLATERAL-01",
    "status": "live",
    "subject": "Collateral-free limit for micro and small enterprises",
    "action": "prohibit",
    "keywords": ["collateral", "security"],
    "dsl": "IF borrower_class == 'MSE' AND facility_amount <= 1000000 "
    "THEN require_collateral = FALSE",
    "threshold": {"value": 1000000, "unit": "INR", "comparator": "<="},
    "linked_policy_clause": CLAUSE,
    "copied_from_policy": True,
}


def bank_rules():
    with open("data/history/rule_repository.json", encoding="utf-8") as f:
        return json.load(f)["rules"]


def resolve(tmp_path, rules):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    ob = Obligation(
        obligation_id="o",
        document_id="d",
        clause_id="c",
        quote="A bank shall not require collateral security for a loan up to Rs. 20,00,000 "
        "to a micro or small enterprise",
        subject="Collateral security for loans to micro or small enterprise",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    return resolve_rule_for_obligation(ob, CLAUSE, *load_rule_repository(path))[2]


@pytest.mark.parametrize("copy_first", [True, False])
def test_the_bank_rule_wins(tmp_path, copy_first):
    own = bank_rules()
    assert resolve(tmp_path, [COPY, *own] if copy_first else [*own, COPY]).rule_id == OWN


@pytest.mark.parametrize("copy_first", [True, False])
def test_the_bank_rule_keeps_a_shared_link(tmp_path, copy_first):
    own = {**next(r for r in bank_rules() if r["rule_id"] == OWN), "linked_policy_clause": CLAUSE}
    assert resolve(tmp_path, [COPY, own] if copy_first else [own, COPY]).rule_id == OWN


def test_a_policy_rule_is_used_and_named_when_no_bank_rule_fits(tmp_path):
    found = resolve(tmp_path, [COPY])
    assert found.rule_id == COPY["rule_id"]
    assert "formed from the policy text" in found.reason
