import inspect
import json
from pathlib import Path
from types import SimpleNamespace

from src.agents.a1_extractor import ExtractedObligation
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.checks.c3_comparator import compare, normalise_amount
from src.contracts.context import ContextPack
from src.contracts.obligation import ThresholdSpec
from tests.fixtures import load_registry


class _StubClient:
    def __init__(self, payload: dict) -> None:
        self._payload = payload
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self._payload)))],
            usage=SimpleNamespace(prompt_tokens=40, completion_tokens=20, total_tokens=60),
        )


def _ob(
    threshold: ThresholdSpec | None = None,
    subject: str = "MSE floating rate term loans",
    clause_id: str = "SYNTHETIC-RBI-2025-26-170::para-3::a",
) -> ExtractedObligation:
    return ExtractedObligation(
        quote="Banks shall not levy any pre-payment charges",
        clause_id=clause_id,
        subject=subject,
        action="prohibit",
        threshold=threshold,
    )


def test_a2_run_accepts_only_context_pack(tmp_path: Path) -> None:
    sig = inspect.signature(A2BlindVerifier.run)
    assert list(sig.parameters.keys()) == ["self", "pack"]

    reg = load_registry("rbi_prepayment_charges_synthetic")
    pack = ContextPack(
        pack_id="CP-syn-0001",
        document_id=reg.document_id,
        target_clauses=[reg.clauses[0]],
        neighbour_clauses=[reg.clauses[1]],
        defined_terms={"MSE": "Micro and Small Enterprises"},
        document_meta={"circular_no": reg.document_id},
    )
    stub = _StubClient(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": reg.clauses[0].text,
                    "subject": "MSEs",
                    "action": "prohibit",
                    "condition": None,
                    "threshold": {"value": 5000000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    llm = LLMClient(
        "a2",
        ModelConfig(provider="nvidia", model="m-a2", fallback="m-fb"),
        client=stub,
        cache_dir=tmp_path,
        use_cache=False,
    )
    out = A2BlindVerifier(client=llm).run(pack)
    assert len(out) == 1
    assert out[0].clause_id == reg.clauses[0].clause_id


def test_c3_identical_and_indian_unit_normalisation_agree() -> None:
    assert normalise_amount("₹20 lakh") == 2_000_000.0
    assert normalise_amount("₹20,00,000") == 2_000_000.0
    assert normalise_amount("1,00,000") == 100_000.0

    a1 = [_ob(ThresholdSpec(value="₹20 lakh", unit="INR", comparator="<="))]
    a2 = [_ob(ThresholdSpec(value="₹20,00,000", unit="INR", comparator="<="))]
    res = compare(a1, a2)
    assert res.agree is True
    assert res.matched == [(0, 0)]
    assert res.field_conflicts == []


def test_c3_threshold_difference_creates_field_conflict() -> None:
    a1 = [_ob(ThresholdSpec(value="₹20 lakh", unit="INR", comparator="<="))]
    a2 = [_ob(ThresholdSpec(value="₹25 lakh", unit="INR", comparator="<="))]
    res = compare(a1, a2)
    assert res.agree is False
    assert len(res.field_conflicts) == 1
    assert res.field_conflicts[0].field == "threshold"


def test_c3_one_sided_obligation() -> None:
    a1 = [
        _ob(),
        _ob(clause_id="SYNTHETIC-RBI-2025-26-170::para-3::b", subject="Website disclosure"),
    ]
    a2 = [_ob()]
    res = compare(a1, a2)
    assert res.agree is False
    assert res.only_in_a1 == [1]
    assert res.only_in_a2 == []


def test_c3_matches_object_subject_with_actor_subject_using_evidence() -> None:
    q1 = (
        "Banks shall not levy any pre-payment charges on floating rate term loans sanctioned to "
        "Micro and Small Enterprises (MSEs) up to ₹50 lakh."
    )
    q2 = (
        "This circular shall come into force with effect from 2026-01-01 and shall be "
        "disclosed prominently on the bank's website."
    )
    a1 = [
        ExtractedObligation(
            clause_id="C1",
            quote=q1,
            subject=(
                "Pre-payment charges on floating rate term loans sanctioned to Micro and "
                "Small Enterprises (MSEs)"
            ),
            action="prohibit",
            threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
        ),
        ExtractedObligation(
            clause_id="C2",
            quote="shall be disclosed prominently on the bank's website.",
            subject="This circular",
            action="disclose",
        ),
    ]
    a2 = [
        ExtractedObligation(
            clause_id="C1",
            quote=q1,
            subject="Banks",
            action="prohibit",
            threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
        ),
        ExtractedObligation(
            clause_id="C2",
            quote=q2,
            subject="bank",
            action="disclose",
        ),
    ]
    res = compare(a1, a2)
    assert res.agree is True
    assert res.matched == [(0, 0), (1, 1)]
    assert res.only_in_a1 == []
    assert res.only_in_a2 == []


def test_c3_does_not_match_same_action_and_threshold_with_different_regulated_subjects() -> None:
    a1 = [
        ExtractedObligation(
            clause_id="C1",
            quote="No pre-payment charges on MSE floating rate term loans up to ₹20 lakh.",
            subject="MSE floating rate term loans",
            action="prohibit",
            threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
        )
    ]
    a2 = [
        ExtractedObligation(
            clause_id="C1",
            quote="No pre-payment charges on individual housing loans up to ₹20 lakh.",
            subject="Individual housing loans",
            action="prohibit",
            threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
        )
    ]
    res = compare(a1, a2)
    assert res.agree is False
    assert res.matched == []
    assert res.only_in_a1 == [0]
    assert res.only_in_a2 == [0]


def test_c3_two_distinct_obligations_same_clause_one_to_one_assignment() -> None:
    from datetime import date

    q_3d = "KFS shall have a validity period of at least three working days for loans >= 7 days"
    q_1d = "and a validity period of one working day for loans having tenor < 7 days."
    a1 = [
        ExtractedObligation(
            clause_id="para-5",
            quote=q_3d,
            subject="KFS validity period >= 7 days",
            action="require",
            condition="tenor >= 7 days",
            threshold=ThresholdSpec(value=3, unit="working_days", comparator=">="),
            effective_date=date(2024, 10, 1),
        ),
        ExtractedObligation(
            clause_id="para-5",
            quote=q_1d,
            subject="KFS validity period < 7 days",
            action="require",
            condition="tenor < 7 days",
            threshold=ThresholdSpec(value=1, unit="working_days", comparator="=="),
            effective_date=date(2024, 10, 1),
        ),
    ]
    a2 = [a1[1], a1[0]]  # reversed order to verify one-to-one evidence-ranked pairing
    res = compare(a1, a2)
    assert res.agree is True
    assert res.matched == [(0, 1), (1, 0)]


def test_c3_different_actions_and_effective_dates_and_ambiguous_candidates() -> None:
    from datetime import date

    ob1 = ExtractedObligation(
        clause_id="C1",
        quote="Banks shall disclose charges on website.",
        subject="Website charges disclosure",
        action="disclose",
        effective_date=date(2026, 1, 1),
    )
    ob2_diff_action = ob1.model_copy(update={"action": "require"})
    res_action = compare([ob1], [ob2_diff_action])
    assert res_action.agree is False
    assert res_action.only_in_a1 == [0]
    assert res_action.only_in_a2 == [0]

    ob2_diff_date = ob1.model_copy(update={"effective_date": date(2026, 4, 1)})
    res_date = compare([ob1], [ob2_diff_date])
    assert res_date.agree is False
    assert len(res_date.field_conflicts) == 1
    assert res_date.field_conflicts[0].field == "effective_date"

    # Ambiguous / unrelated quote and subject -> conservative non-match
    ob_ambig = ExtractedObligation(
        clause_id="C1",
        quote="Unrelated obligation text in another sentence.",
        subject="Quarterly regulatory reporting",
        action="disclose",
    )
    res_ambig = compare([ob1], [ob_ambig])
    assert res_ambig.agree is False
    assert res_ambig.matched == []
