"""Unit tests for Item 2: A1 truncation splits batch 4->2->1 before retrying."""

from __future__ import annotations

from typing import Any

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import SourceKind
from src.contracts.errors import AgentError
from src.contracts.fragment import TextFragment
from src.knowledge.loader import extract_policy_forms


def _make_clause(doc_id: str, idx: int, text: str) -> Clause:
    return Clause(
        clause_id=f"{doc_id}::{idx}",
        document_id=doc_id,
        heading_path=[f"Clause {idx}"],
        text=text,
        char_start=0,
        char_end=len(text),
        fragments=[
            TextFragment(
                page=1,
                bbox=(0.0, 0.0, 100.0, 20.0),
                text=text,
                source=SourceKind.NATIVE,
                confidence=1.0,
            )
        ],
    )


class _RecordingExtractor:
    """Fake extractor that truncates any batch > 1 or containing a poison clause."""

    _system_prompt = "test-prompt"

    def __init__(self, poison_id: str) -> None:
        self.poison_id = poison_id
        self.calls: list[tuple[list[str], bool]] = []

    def consume_quarantined(self) -> list[Any]:
        return []

    def run(
        self,
        clauses: list[Clause],
        *,
        retry_on_invalid_json: bool = True,
    ) -> list[Any]:
        ids = [c.clause_id for c in clauses]
        self.calls.append((ids, retry_on_invalid_json))
        if len(clauses) > 1:
            raise AgentError("a1", 0, "Invalid JSON: EOF while parsing object")
        if clauses[0].clause_id == self.poison_id:
            raise AgentError("a1", 1, "Schema validation failed after retry: EOF")
        return []


def test_extract_policy_forms_splits_4_to_2_to_1_before_retry_and_isolates_failure() -> None:
    clauses = [_make_clause("POL", i, f"Policy clause text {i}.") for i in range(1, 5)]
    reg = ClauseRegistry(
        document_id="POL",
        clauses=clauses,
        full_text="\n".join(c.text for c in clauses),
    )
    ext = _RecordingExtractor(poison_id="POL::3")
    failed: list[dict[str, Any]] = []

    forms, rejected = extract_policy_forms(reg, ext, batch_size=4, failed_out=failed)

    assert forms == {}
    # Order proves 4 -> (2, 2) -> (1, 1, 1, 1), with retry disabled for batches > 1.
    assert ext.calls == [
        (["POL::1", "POL::2", "POL::3", "POL::4"], False),
        (["POL::1", "POL::2"], False),
        (["POL::1"], True),
        (["POL::2"], True),
        (["POL::3", "POL::4"], False),
        (["POL::3"], True),
        (["POL::4"], True),
    ]
    assert len(failed) == 1
    assert failed[0]["clause_id"] == "POL::3"
    assert any(r["clause_id"] == "POL::3" for r in rejected)
