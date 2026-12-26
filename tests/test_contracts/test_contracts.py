from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.envelope import Envelope, Response, Usage
from src.contracts.errors import AgentError, CheckFailed, DocIntelError, PipelineError
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation, ThresholdSpec


def _make_clause(
    clause_id: str = "RBI-2025-26-170::para-1::a",
    text: str = "Banks shall not levy any pre-payment charges on floating rate loans.",
    source: SourceKind = SourceKind.NATIVE,
    confidence: float = 1.0,
) -> Clause:
    frag = TextFragment(
        text=text,
        page=1,
        bbox=(72.0, 100.0, 520.0, 130.0),
        source=source,
        confidence=confidence,
        ocr_engine="rapidocr" if source == SourceKind.OCR else None,
        block_index=0,
    )
    return Clause(
        clause_id=clause_id,
        document_id="RBI/2025-26/170",
        heading_path=["Part A", "1."],
        text=text,
        fragments=[frag],
        char_start=0,
        char_end=len(text),
        page_start=1,
        page_end=1,
    )


def test_clause_registry_find_quote_exact_and_whitespace_only() -> None:
    c = _make_clause(
        text="Banks  shall\nnot   levy any pre-payment charges on floating rate loans."
    )
    reg = ClauseRegistry(document_id="RBI/2025-26/170", clauses=[c], full_text=c.text)

    hits = reg.find_quote("shall not levy any pre-payment charges")
    assert hits == [(c.clause_id, 7)]
    assert c.text[hits[0][1] :].startswith("shall")

    # Paraphrase or punctuation change must NOT match
    assert reg.find_quote("shall not charge any pre-payment fees") == []
    assert reg.find_quote("shall not levy any prepayment charges") == []
    assert reg.find_quote("   ") == []


def test_contract_models_forbid_extra_fields_and_enforce_fragment_invariants() -> None:
    with pytest.raises(ValidationError):
        TextFragment(
            text="unexpected field",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            block_index=0,
            unknown_seam_field=True,  # type: ignore[call-arg]
        )

    # NATIVE requires confidence == 1.0 and ocr_engine is None
    with pytest.raises(ValidationError):
        TextFragment(
            text="bad native conf",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.NATIVE,
            confidence=0.9,
            block_index=0,
        )
    with pytest.raises(ValidationError):
        TextFragment(
            text="bad native engine",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine="rapidocr",
            block_index=0,
        )

    # OCR accepts unmodified engine confidence up to 1.0 when a non-empty engine is set,
    # while still rejecting missing ocr_engine or confidence > 1.0
    ocr_unit = TextFragment(
        text="sharp ocr header",
        page=1,
        bbox=(0.0, 0.0, 10.0, 10.0),
        source=SourceKind.OCR,
        confidence=1.0,
        ocr_engine="rapidocr",
        block_index=0,
    )
    assert ocr_unit.confidence == 1.0
    with pytest.raises(ValidationError):
        TextFragment(
            text="bad ocr conf",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.OCR,
            confidence=1.05,
            ocr_engine="rapidocr",
            block_index=0,
        )
    with pytest.raises(ValidationError):
        TextFragment(
            text="bad ocr engine",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.OCR,
            confidence=0.85,
            ocr_engine=None,
            block_index=0,
        )


def test_enums_match_interface_contract_casing() -> None:
    assert DocType.CIRCULAR.value == "circular"
    assert DocType.POLICY.value == "policy"
    assert DocType.RULE_EXPORT.value == "rule_export"
    assert RelationKind.NEW.value == "new"
    assert RelationKind.AMENDED.value == "amended"
    assert RelationKind.SUPERSEDING.value == "superseding"
    assert RelationKind.UNKNOWN.value == "unknown"
    assert SourceKind.NATIVE.value == "native"
    assert SourceKind.OCR.value == "ocr"


def test_clause_ocr_and_confidence_properties() -> None:
    native = _make_clause(source=SourceKind.NATIVE, confidence=1.0)
    assert native.has_ocr is False
    assert native.min_confidence == 1.0

    ocr = _make_clause(source=SourceKind.OCR, confidence=0.84)
    assert ocr.has_ocr is True
    assert ocr.min_confidence == 0.84


def test_fragment_validation() -> None:
    with pytest.raises(ValidationError):
        TextFragment(
            text="bad page",
            page=0,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            block_index=0,
        )


def test_document_record_and_context_pack() -> None:
    c = _make_clause()
    pack = ContextPack(
        pack_id="CP-rbi-170-0001",
        document_id="RBI/2025-26/170",
        target_clauses=[c],
        neighbour_clauses=[],
        defined_terms={"MSE": "Micro and Small Enterprises"},
        document_meta={"circular_no": "RBI/2025-26/170"},
    )
    assert pack.pack_id == "CP-rbi-170-0001"

    rec = DocumentRecord(
        document_id="RBI/2025-26/170",
        doc_type=DocType.CIRCULAR,
        circular_no="RBI/2025-26/170",
        title="Pre-payment Charges",
        issue_date=date(2025, 10, 1),
        pdf_sha256="abc123",
        storage_path="storage/rbi.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=5,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )
    assert rec.doc_type == DocType.CIRCULAR


def test_envelope_obligation_and_errors() -> None:
    env = Envelope(
        trace_id="t1",
        span_id="s1",
        **{"from": "orchestrator"},
        to="a1",
        role="extractor",
        schema_name="obligation_extract/v1",
        context_scope=["clauses:raw"],
        payload={},
        idempotency_key="k1",
        created_at=datetime.now(UTC),
    )
    assert env.from_ == "orchestrator"

    resp = Response(envelope_id="s1", status="ok", payload={}, usage=Usage(total_tokens=10))
    assert resp.status == "ok"

    ob = Obligation(
        obligation_id="ob-1",
        document_id="RBI/2025-26/170",
        clause_id="RBI-2025-26-170::para-1::a",
        quote="Banks shall not levy any pre-payment charges",
        subject="MSE borrowers",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    assert ob.version == 1

    assert issubclass(DocIntelError, PipelineError)
    assert issubclass(AgentError, PipelineError)
    assert issubclass(CheckFailed, PipelineError)


def test_document_record_issue_date_json_round_trip() -> None:
    base = {
        "document_id": "POL/2026/1",
        "doc_type": DocType.POLICY,
        "title": "Credit Policy",
        "pdf_sha256": "a" * 64,
        "storage_path": "storage/policy.pdf",
        "relation": RelationKind.NEW,
        "relates_to": [],
        "page_count": 2,
        "ocr_page_count": 0,
        "is_scanned_doc": False,
        "ingested_at": datetime.now(UTC),
    }

    cases = [
        (date(2026, 8, 18), "day", date),
        ("2026-08-18", "day", date),
        ("2026-08", "month", str),
        ("2026", "year", str),
    ]
    for raw_date, expected_precision, expected_type in cases:
        rec = DocumentRecord(**base, issue_date=raw_date)
        assert rec.issue_date_precision == expected_precision
        assert type(rec.issue_date) is expected_type

        as_dict = rec.model_dump(mode="json")
        reloaded_dict = DocumentRecord.model_validate(as_dict)
        assert reloaded_dict.issue_date == rec.issue_date
        assert type(reloaded_dict.issue_date) is expected_type
        assert reloaded_dict.issue_date_precision == expected_precision

        as_json = rec.model_dump_json()
        reloaded_json = DocumentRecord.model_validate_json(as_json)
        assert reloaded_json.issue_date == rec.issue_date
        assert type(reloaded_json.issue_date) is expected_type
        assert reloaded_json.issue_date_precision == expected_precision

    for bad in ("18-08-2026", "2026-13-45"):
        with pytest.raises(ValidationError, match="issue_date string must be ISO date"):
            DocumentRecord(**base, issue_date=bad)
