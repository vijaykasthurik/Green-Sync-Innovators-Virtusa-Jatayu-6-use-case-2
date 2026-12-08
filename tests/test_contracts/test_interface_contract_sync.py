import ast
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

import src.contracts as contracts_pkg
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, PageBucket, RelationKind, SourceKind
from src.contracts.fragment import TextFragment


def _native_fragment(text: str = "Sample text", block_index: int = 0) -> TextFragment:
    return TextFragment(
        text=text,
        page=1,
        bbox=(10.0, 20.0, 200.0, 40.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        ocr_engine=None,
        block_index=block_index,
    )


def _field_has_default(val_node: ast.expr | None) -> bool:
    if val_node is None:
        return False
    if (
        isinstance(val_node, ast.Call)
        and isinstance(val_node.func, ast.Name)
        and val_node.func.id == "Field"
    ):
        kw_names = {kw.arg for kw in val_node.keywords if kw.arg is not None}
        if "default" in kw_names or "default_factory" in kw_names:
            return True
        return bool(
            val_node.args
            and not (
                isinstance(val_node.args[0], ast.Constant) and val_node.args[0].value is Ellipsis
            )
        )
    return True


def _extract_contract_specs_from_ast(
    source: str,
) -> tuple[dict[str, dict[str, tuple[str, bool, str | None]]], dict[str, dict[str, str]]]:
    tree = ast.parse(source)
    models: dict[str, dict[str, tuple[str, bool, str | None]]] = {}
    enums: dict[str, dict[str, str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        base_names = {ast.unparse(b) for b in node.bases}
        if "BaseModel" in base_names or "BaseSettings" in base_names:
            fields: dict[str, tuple[str, bool, str | None]] = {}
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    ann = ast.unparse(stmt.annotation)
                    has_default = _field_has_default(stmt.value)
                    default_src = ast.unparse(stmt.value) if stmt.value is not None else None
                    fields[stmt.target.id] = (ann, has_default, default_src)
            models[node.name] = fields
        elif "StrEnum" in base_names:
            members: dict[str, str] = {}
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                ):
                    members[stmt.targets[0].id] = stmt.value.value
            enums[node.name] = members
    return models, enums


def test_interface_contract_doc_matches_src_contracts_models_and_enums() -> None:
    root = Path(__file__).resolve().parents[2]
    doc_path = root / "docs" / "INTERFACE_CONTRACT.md"
    doc_text = doc_path.read_text(encoding="utf-8")

    code_blocks = re.findall(r"```python\s*\n(.*?)```", doc_text, flags=re.DOTALL)
    doc_models: dict[str, dict[str, tuple[str, bool, str | None]]] = {}
    doc_enums: dict[str, dict[str, str]] = {}
    for blk in code_blocks:
        m, e = _extract_contract_specs_from_ast(blk)
        doc_models.update(m)
        doc_enums.update(e)

    code_models: dict[str, dict[str, tuple[str, bool, str | None]]] = {}
    code_enums: dict[str, dict[str, str]] = {}
    for py_file in (root / "src" / "contracts").glob("*.py"):
        m, e = _extract_contract_specs_from_ast(py_file.read_text(encoding="utf-8"))
        code_models.update(m)
        code_enums.update(e)

    exported_models = [
        obj
        for obj in vars(contracts_pkg).values()
        if isinstance(obj, type)
        and issubclass(obj, BaseModel)
        and obj.__module__.startswith("src.contracts.")
    ]
    expected_model_names = {cls.__name__ for cls in exported_models}
    assert expected_model_names <= set(doc_models.keys())
    assert expected_model_names <= set(code_models.keys())

    for cls in exported_models:
        name = cls.__name__
        runtime_fields = cls.model_fields
        assert list(doc_models[name].keys()) == list(runtime_fields.keys())
        assert list(code_models[name].keys()) == list(runtime_fields.keys())
        for fname, mf in runtime_fields.items():
            doc_ann, doc_has_def, doc_def_src = doc_models[name][fname]
            code_ann, code_has_def, code_def_src = code_models[name][fname]
            assert doc_ann == code_ann, f"{name}.{fname}: doc type {doc_ann!r} != {code_ann!r}"
            assert doc_has_def == code_has_def
            assert doc_def_src == code_def_src
            assert doc_has_def == (not mf.is_required())

    for enum_cls in (SourceKind, PageBucket, RelationKind, DocType):
        ename = enum_cls.__name__
        assert ename in doc_enums
        assert ename in code_enums
        expected_members = {m.name: m.value for m in enum_cls}
        assert doc_enums[ename] == expected_members
        assert code_enums[ename] == expected_members


def test_reconciled_models_enforce_extra_forbid_and_track_a_semantics() -> None:
    for model_cls in (TextFragment, Clause, ClauseRegistry, ContextPack, DocumentRecord):
        assert model_cls.model_config.get("extra") == "forbid"

    low_frag = TextFragment(
        text="Garbled token from degraded cell.",
        page=1,
        bbox=(10.0, 50.0, 200.0, 70.0),
        source=SourceKind.OCR,
        confidence=0.61,
        ocr_engine="doctr",
        block_index=1,
        warnings=("confidence: 0.6100 below 0.85",),
        low_confidence=True,
    )
    clean_frag = _native_fragment("Collateral-free loans up to Rs. 20 lakh.", block_index=0)
    assert low_frag.groundable is False

    flagged_clause = Clause(
        clause_id="DOC::1",
        document_id="DOC",
        heading_path=("1.",),
        text=f"{clean_frag.text} {low_frag.text}",
        fragments=(clean_frag, low_frag),
        char_start=0,
        char_end=len(clean_frag.text) + 1 + len(low_frag.text),
        page_start=1,
        page_end=1,
    )
    assert flagged_clause.requires_review is True
    assert flagged_clause.needs_human_review is True
    assert len({clean_frag, low_frag}) == 2
    assert len({flagged_clause, flagged_clause.model_copy()}) == 1

    reg = ClauseRegistry(document_id="DOC", clauses=[flagged_clause], full_text=flagged_clause.text)
    assert reg.find_quote("Collateral-free loans up to Rs. 20 lakh.") == [("DOC::1", 0)]
    assert reg.find_quote("Garbled token from degraded cell.") == []
    assert len(reg.find_quote_spans("Garbled token from degraded cell.")) == 1

    pack = ContextPack(
        pack_id="CP-doc-0001",
        document_id="DOC",
        target_clauses=[flagged_clause],
        neighbour_clauses=[],
        defined_terms={},
        document_meta={"subject": "DOC"},
    )
    assert pack.requires_review is True
    assert any("0.6100 below 0.85" in r for r in pack.review_reasons)

    month_rec = DocumentRecord(
        document_id="KVB-MSME-POLICY-test",
        doc_type=DocType.POLICY,
        title="MSME Policy",
        issue_date="2026-09",
        issue_date_source_text="September - 2026",
        pdf_sha256="abc123",
        storage_path="storage/kvb.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=25,
        ocr_page_count=1,
        is_scanned_doc=False,
        ingested_at=datetime(2026, 9, 1, tzinfo=UTC),
    )
    assert month_rec.issue_date_precision == "month"

    with pytest.raises(ValidationError):
        ClauseRegistry(
            document_id="DOC",
            clauses=[],
            full_text="",
            unexpected_extra="nope",  # type: ignore[call-arg]
        )
