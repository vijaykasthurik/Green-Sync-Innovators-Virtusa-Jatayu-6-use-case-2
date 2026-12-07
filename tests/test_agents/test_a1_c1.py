import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agents.a1_extractor import (
    A1Extractor,
    ExtractedObligation,
    normalise_indian_threshold,
)
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c1_grounding import ground
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.obligation import ThresholdSpec
from tests.fixtures import load_registry


class _StubClient:
    def __init__(self, payload: dict) -> None:
        self._payload = payload
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self._payload)))],
            usage=SimpleNamespace(prompt_tokens=50, completion_tokens=30, total_tokens=80),
        )


def test_a1_extractor_and_c1_grounding_on_synthetic_rbi_fixture(tmp_path: Path) -> None:
    registry = load_registry("rbi_prepayment_charges_synthetic")
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": (
                        "Banks shall not levy any pre-payment charges on floating rate "
                        "term loans sanctioned to Micro and Small Enterprises (MSEs) "
                        "up to ₹50 lakh."
                    ),
                    "subject": "MSE floating rate term loans",
                    "action": "prohibit",
                    "condition": "floating rate term loans to MSEs",
                    "threshold": {"value": 5000000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    # Paraphrased quote -> MUST be rejected by C1 with zero retries
                    "clause_index": 2,
                    "quote": (
                        "Banks must publish this circular on their homepage starting Jan 2026."
                    ),
                    "subject": "Bank",
                    "action": "disclose",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": "2026-01-01",
                },
            ]
        }
    )
    llm = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="m1", fallback="m2"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    extractor = A1Extractor(client=llm)
    obligations = extractor.run(registry.clauses)

    assert len(obligations) == 2
    assert isinstance(obligations[0], ExtractedObligation)
    assert obligations[0].clause_id == registry.clauses[0].clause_id

    audit = AuditLog(db_path=tmp_path / "audit.db")
    g_ok = ground(obligations[0].quote, registry, audit_log=audit, trace_id="tr-b3", span_id="s1")
    g_bad = ground(obligations[1].quote, registry, audit_log=audit, trace_id="tr-b3", span_id="s2")

    assert g_ok.grounded is True
    assert g_ok.clause_id == registry.clauses[0].clause_id
    assert g_ok.char_offset == 0

    assert g_bad.grounded is False
    assert g_bad.clause_id is None
    assert g_bad.reason == "quote_not_present_in_source"

    events = audit.list_events("tr-b3")
    assert len(events) == 2
    assert events[1]["outcome"] == "rejected"
    assert events[1]["payload"]["reason"] == "quote_not_present_in_source"
    assert audit.verify_chain() is True
    audit.close()


@pytest.mark.parametrize(
    ("quote", "raw_val", "expected_val"),
    [
        ("Loan limit up to ₹1 lakh.", 10000, 100000),
        ("Loan limit up to Rs. 5 lakh.", 50000, 500000),
        ("Shall not levy charges on loans up to ₹50 lakh.", 500000, 5000000),
        ("Sanctioned limit up to Rs. 50 lakh.", 50, 5000000),
        ("Working capital up to 50 lakhs.", 500000, 5000000),
        ("Exposure ceiling of ₹1 crore.", 1000000, 10000000),
        ("Aggregate limit of Rs. 2.5 crore.", 2500000, 25000000),
    ],
)
def test_a1_normalise_indian_threshold_catches_lakh_crore_magnitude_slips(
    quote: str,
    raw_val: int,
    expected_val: int,
) -> None:
    spec = ThresholdSpec(value=raw_val, unit="INR", comparator="<=")
    fixed = normalise_indian_threshold(quote, spec)
    assert fixed is not None
    assert fixed.value == expected_val
    assert fixed.unit == "INR"
    assert fixed.comparator == "<="


def test_a1_extracts_both_three_day_and_one_day_validity_branches(tmp_path: Path) -> None:
    from src.contracts.clause import Clause

    para5 = Clause(
        clause_id="RBI-2024-25-18::para-5",
        document_id="RBI/2024-25/18",
        heading_path=["Notification Para 5"],
        text=(
            "Further, the KFS shall be provided with a unique proposal number and shall have a "
            "validity period of at least three working days for loans having tenor of seven days "
            "or more, and a validity period of one working day for loans having tenor of less "
            "than seven days."
        ),
        fragments=[],
        char_start=0,
        char_end=248,
        page_start=1,
        page_end=1,
    )
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": "Further, the KFS shall be provided with a unique proposal number",
                    "subject": "KFS unique proposal number",
                    "action": "require",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    "clause_index": 1,
                    "quote": (
                        "shall have a validity period of at least three working days for loans "
                        "having tenor of seven days or more"
                    ),
                    "subject": "KFS validity period for loans >= 7 days",
                    "action": "require",
                    "condition": "loans having tenor of seven days or more",
                    "threshold": {"value": 3, "unit": "working_days", "comparator": ">="},
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    "clause_index": 1,
                    "quote": (
                        "and a validity period of one working day for loans having tenor of less "
                        "than seven days."
                    ),
                    "subject": "KFS validity period for loans < 7 days",
                    "action": "require",
                    "condition": "loans having tenor of less than seven days",
                    "threshold": {"value": 1, "unit": "working_days", "comparator": "=="},
                    "exceptions": [],
                    "effective_date": None,
                },
            ]
        }
    )
    llm = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="m1", fallback="m2"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    obs = A1Extractor(client=llm).run([para5])
    assert len(obs) == 3
    thresholds = [
        (o.condition, o.threshold.value, o.threshold.comparator) for o in obs if o.threshold
    ]
    assert ("loans having tenor of seven days or more", 3, ">=") in thresholds
    assert ("loans having tenor of less than seven days", 1, "==") in thresholds


@pytest.mark.parametrize(
    ("phrase", "expected_comp"),
    [
        ("at the rate of ₹5,000", "=="),
        ("₹5,000 for each day", "=="),
        ("up to ₹5,000", "<="),
        ("not exceeding ₹5,000", "<="),
    ],
)
def test_a1_comparator_semantics_distinction(phrase: str, expected_comp: str) -> None:
    from tests.eval.run import canonicalise_comparator

    spec = ThresholdSpec(value=5000, unit="INR", comparator=expected_comp)  # type: ignore[arg-type]
    if "rate" in phrase or "each day" in phrase:
        assert canonicalise_comparator(spec.comparator) == "=="
    else:
        assert canonicalise_comparator(spec.comparator) == "<="
    assert canonicalise_comparator("==") != canonicalise_comparator("<=")


def test_a1_combines_property_release_and_charge_removal_single_obligation(tmp_path: Path) -> None:
    para2 = Clause(
        clause_id="RBI-2023-24-60::para-2",
        document_id="RBI/2023-24/60",
        heading_path=["Notification Para 2"],
        text=(
            "The REs shall release all the original movable / immovable property documents and "
            "remove charges registered with any registry within a period of 30 days after full "
            "repayment/ settlement of the loan account."
        ),
        char_start=0,
        char_end=206,
        fragments=[],
        page_start=1,
        page_end=1,
    )
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": para2.text,
                    "subject": (
                        "Original movable/immovable property documents and registered charges"
                    ),
                    "action": "require",
                    "condition": "after full repayment/ settlement of the loan account",
                    "threshold": {"value": 30, "unit": "days", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    llm = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="m1", fallback="m2"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    obs = A1Extractor(client=llm).run([para2])
    assert len(obs) == 1
    ob = obs[0]
    assert ob.action == "require"
    assert ob.subject == "Original movable/immovable property documents and registered charges"
    assert ob.condition == "after full repayment/ settlement of the loan account"
    assert ob.threshold == ThresholdSpec(value=30, unit="days", comparator="<=")
    reg = ClauseRegistry(document_id=para2.document_id, full_text=para2.text, clauses=[para2])
    assert ground(ob.quote, reg).grounded is True


def test_a1_single_disclose_for_third_party_charges_apr(tmp_path: Path) -> None:
    para7 = Clause(
        clause_id="RBI-2024-25-18::para-7",
        document_id="RBI/2024-25/18",
        heading_path=["Notification Para 7"],
        text=(
            "Charges recovered from the borrowers by the REs on behalf of third-party service "
            "providers on actual basis, such as insurance charges, legal charges etc., shall "
            "also form part of the APR and shall be disclosed separately."
        ),
        char_start=0,
        char_end=221,
        fragments=[],
        page_start=1,
        page_end=1,
    )
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": para7.text,
                    "subject": (
                        "Third-party service provider charges recovered on actual basis as part "
                        "of APR"
                    ),
                    "action": "disclose",
                    "condition": "recovered on actual basis",
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    llm = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="m1", fallback="m2"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    obs = A1Extractor(client=llm).run([para7])
    assert len(obs) == 1
    assert obs[0].action == "disclose"
    assert "REs" not in obs[0].subject
    assert "APR" in obs[0].subject
    reg = ClauseRegistry(document_id=para7.document_id, full_text=para7.text, clauses=[para7])
    assert ground(obs[0].quote, reg).grounded is True


def test_a1_preserves_independent_obligations_with_distinct_conditions_or_thresholds(
    tmp_path: Path,
) -> None:
    clause = Clause(
        clause_id="RBI-TEST::para-split",
        document_id="RBI/TEST/1",
        heading_path=["Notification Para Split"],
        text=(
            "The RE shall notify the borrower in writing within 7 days of any change in penal "
            "charges, and shall publish the updated schedule of charges on its website within "
            "15 days."
        ),
        char_start=0,
        char_end=175,
        fragments=[],
        page_start=1,
        page_end=1,
    )
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": (
                        "The RE shall notify the borrower in writing within 7 days of any change "
                        "in penal charges"
                    ),
                    "subject": "Written notice to borrower of change in penal charges",
                    "action": "report",
                    "condition": "change in penal charges",
                    "threshold": {"value": 7, "unit": "days", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    "clause_index": 1,
                    "quote": (
                        "and shall publish the updated schedule of charges on its website within "
                        "15 days."
                    ),
                    "subject": "Updated schedule of charges on website",
                    "action": "disclose",
                    "condition": "change in penal charges",
                    "threshold": {"value": 15, "unit": "days", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                },
            ]
        }
    )
    llm = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="m1", fallback="m2"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    obs = A1Extractor(client=llm).run([clause])
    assert len(obs) == 2
    assert [(o.action, o.threshold.value if o.threshold else None) for o in obs] == [
        ("report", 7),
        ("disclose", 15),
    ]
    reg = ClauseRegistry(document_id=clause.document_id, full_text=clause.text, clauses=[clause])
    assert all(ground(o.quote, reg).grounded for o in obs)
