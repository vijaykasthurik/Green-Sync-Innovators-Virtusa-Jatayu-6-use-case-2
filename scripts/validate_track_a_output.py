"""Standalone Track A contract output validator for persisted Record + Registry JSON files.

Usage:
    python -m scripts.validate_track_a_output <record.json> <registry.json>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment

_LOW_CONFIDENCE_FLOOR = 0.85


@dataclass(frozen=True)
class ValidationReport:
    """Read-only summary produced by validating one DocumentRecord + ClauseRegistry JSON pair."""

    passed: bool
    checks: dict[str, bool]
    errors: list[str]
    document_id: str | None = None
    clause_count: int = 0
    fragment_count: int = 0


def _missing_required_fields(raw: dict[str, Any], model_cls: type[BaseModel]) -> list[str]:
    return [
        name for name, mf in model_cls.model_fields.items() if mf.is_required() and name not in raw
    ]


def _is_flagged_raw_fragment(raw_frag: dict[str, Any]) -> bool:
    source = raw_frag.get("source")
    conf = raw_frag.get("confidence")
    is_ocr_low = (
        source == SourceKind.OCR.value
        and isinstance(conf, int | float)
        and not isinstance(conf, bool)
        and float(conf) < _LOW_CONFIDENCE_FLOOR
    )
    return bool(
        raw_frag.get("low_confidence")
        or raw_frag.get("lexical_doubt")
        or raw_frag.get("warnings")
        or is_ocr_low
        or raw_frag.get("groundable") is False
    )


def validate_contract_json(
    raw_record: Any,
    raw_registry: Any,
) -> ValidationReport:
    """Validate raw JSON payloads for DocumentRecord and ClauseRegistry without side effects."""
    errors: list[str] = []
    checks = {
        "required_fields_and_types": True,
        "enum_values": True,
        "clause_id_prefix": True,
        "offset_round_trip": True,
        "fragment_flagging_and_confidence": True,
        "clause_review_flags": True,
    }

    if not isinstance(raw_record, dict):
        checks["required_fields_and_types"] = False
        return ValidationReport(
            passed=False,
            checks=checks,
            errors=["record JSON root must be an object"],
        )
    if not isinstance(raw_registry, dict):
        checks["required_fields_and_types"] = False
        return ValidationReport(
            passed=False,
            checks=checks,
            errors=["registry JSON root must be an object"],
        )

    # 1. Explicit raw enum checks before Pydantic validation.
    valid_doc_types = {m.value for m in DocType}
    valid_relations = {m.value for m in RelationKind}
    valid_sources = {m.value for m in SourceKind}

    rec_doc_type = raw_record.get("doc_type")
    if rec_doc_type not in valid_doc_types:
        checks["enum_values"] = False
        errors.append(
            f"DocumentRecord.doc_type {rec_doc_type!r} not in DocType {sorted(valid_doc_types)}"
        )

    rec_relation = raw_record.get("relation")
    if rec_relation not in valid_relations:
        checks["enum_values"] = False
        errors.append(
            f"DocumentRecord.relation {rec_relation!r} not in RelationKind"
            f" {sorted(valid_relations)}"
        )

    # 2. Required contract fields explicitly present on raw JSON dicts.
    rec_missing = _missing_required_fields(raw_record, DocumentRecord)
    if rec_missing:
        checks["required_fields_and_types"] = False
        errors.append(f"DocumentRecord missing required field(s): {rec_missing}")

    reg_missing = _missing_required_fields(raw_registry, ClauseRegistry)
    if reg_missing:
        checks["required_fields_and_types"] = False
        errors.append(f"ClauseRegistry missing required field(s): {reg_missing}")

    raw_clauses = raw_registry.get("clauses")
    if not isinstance(raw_clauses, list):
        checks["required_fields_and_types"] = False
        errors.append("ClauseRegistry.clauses must be a list")
        raw_clauses = []

    frag_count_raw = 0
    for c_idx, raw_clause in enumerate(raw_clauses):
        if not isinstance(raw_clause, dict):
            checks["required_fields_and_types"] = False
            errors.append(f"clauses[{c_idx}] must be an object")
            continue
        c_missing = _missing_required_fields(raw_clause, Clause)
        if c_missing:
            checks["required_fields_and_types"] = False
            errors.append(f"clauses[{c_idx}] missing required field(s): {c_missing}")

        raw_frags = raw_clause.get("fragments")
        if not isinstance(raw_frags, list):
            checks["required_fields_and_types"] = False
            errors.append(f"clauses[{c_idx}].fragments must be a list")
            continue

        clause_has_flagged = False
        for f_idx, raw_frag in enumerate(raw_frags):
            frag_count_raw += 1
            if not isinstance(raw_frag, dict):
                checks["required_fields_and_types"] = False
                errors.append(f"clauses[{c_idx}].fragments[{f_idx}] must be an object")
                continue

            f_missing = _missing_required_fields(raw_frag, TextFragment)
            if f_missing:
                checks["required_fields_and_types"] = False
                errors.append(
                    f"clauses[{c_idx}].fragments[{f_idx}] missing required field(s): {f_missing}"
                )

            f_src = raw_frag.get("source")
            if f_src not in valid_sources:
                checks["enum_values"] = False
                errors.append(
                    f"clauses[{c_idx}].fragments[{f_idx}].source {f_src!r} "
                    f"not in SourceKind {sorted(valid_sources)}"
                )

            conf = raw_frag.get("confidence")
            if (
                not isinstance(conf, int | float)
                or isinstance(conf, bool)
                or not (0.0 <= float(conf) <= 1.0)
            ):
                checks["fragment_flagging_and_confidence"] = False
                errors.append(
                    f"clauses[{c_idx}].fragments[{f_idx}].confidence {conf!r} must be in [0.0, 1.0]"
                )
            else:
                conf_val = float(conf)
                is_low = bool(raw_frag.get("low_confidence"))
                is_lex = bool(raw_frag.get("lexical_doubt"))
                warns = raw_frag.get("warnings") or []

                if f_src == SourceKind.OCR.value:
                    if not raw_frag.get("ocr_engine"):
                        checks["fragment_flagging_and_confidence"] = False
                        errors.append(
                            f"clauses[{c_idx}].fragments[{f_idx}] OCR fragment missing ocr_engine"
                        )
                    if conf_val < _LOW_CONFIDENCE_FLOOR and not is_low:
                        checks["fragment_flagging_and_confidence"] = False
                        errors.append(
                            f"clauses[{c_idx}].fragments[{f_idx}] confidence {conf_val:.4f} < 0.85 "
                            "must set low_confidence=True"
                        )
                    if is_lex and not is_low and conf_val < _LOW_CONFIDENCE_FLOOR:
                        checks["fragment_flagging_and_confidence"] = False
                        errors.append(
                            f"clauses[{c_idx}].fragments[{f_idx}] lexical_doubt fragment has "
                            f"lowered confidence {conf_val:.4f} < 0.85 without low_confidence=True"
                        )
                elif f_src == SourceKind.NATIVE.value:
                    if conf_val != 1.0 or raw_frag.get("ocr_engine") is not None:
                        checks["fragment_flagging_and_confidence"] = False
                        errors.append(
                            f"clauses[{c_idx}].fragments[{f_idx}] NATIVE fragment violates "
                            "confidence==1.0 / ocr_engine is None"
                        )

                if (
                    is_low
                    or is_lex
                    or bool(warns)
                    or (f_src == SourceKind.OCR.value and conf_val < _LOW_CONFIDENCE_FLOOR)
                ):
                    clause_has_flagged = True
                    if raw_frag.get("groundable") is not False:
                        checks["fragment_flagging_and_confidence"] = False
                        errors.append(
                            f"clauses[{c_idx}].fragments[{f_idx}] flagged fragment must carry "
                            f"groundable=False (got {raw_frag.get('groundable')!r})"
                        )
                elif _is_flagged_raw_fragment(raw_frag):
                    clause_has_flagged = True

        if clause_has_flagged:
            if raw_clause.get("requires_review") is not True:
                checks["clause_review_flags"] = False
                errors.append(
                    f"clauses[{c_idx}] ({raw_clause.get('clause_id', '?')}) contains flagged "
                    f"fragment(s) but requires_review is {raw_clause.get('requires_review')!r}"
                )
            if not raw_clause.get("review_reasons"):
                checks["clause_review_flags"] = False
                errors.append(
                    f"clauses[{c_idx}] ({raw_clause.get('clause_id', '?')}) missing review_reasons"
                )

    # 3. Full Pydantic schema validation.
    record: DocumentRecord | None = None
    registry: ClauseRegistry | None = None
    try:
        record = DocumentRecord.model_validate(raw_record)
    except ValidationError as exc:
        checks["required_fields_and_types"] = False
        errors.append(f"DocumentRecord validation error: {exc}")

    try:
        registry = ClauseRegistry.model_validate(raw_registry)
    except ValidationError as exc:
        checks["required_fields_and_types"] = False
        errors.append(f"ClauseRegistry validation error: {exc}")

    if record is None or registry is None:
        return ValidationReport(
            passed=False,
            checks=checks,
            errors=errors,
            document_id=raw_record.get("document_id"),
            clause_count=len(raw_clauses),
            fragment_count=frag_count_raw,
        )

    # 4. Cross-object identity & clause_id prefix checks.
    if registry.document_id != record.document_id:
        checks["clause_id_prefix"] = False
        errors.append(
            f"registry.document_id ({registry.document_id!r}) != "
            f"record.document_id ({record.document_id!r})"
        )

    doc_slug = re.sub(r"[/.]+", "-", record.document_id.strip()).strip("-")
    for clause in registry.clauses:
        if not (
            clause.clause_id.startswith(record.document_id)
            or (doc_slug and clause.clause_id.startswith(doc_slug))
        ):
            checks["clause_id_prefix"] = False
            errors.append(
                f"clause_id {clause.clause_id!r} is not prefixed with "
                f"record.document_id {record.document_id!r}"
            )
            break

    # 5. Offset consistency check.
    full_len = len(registry.full_text)
    for clause in registry.clauses:
        if not (0 <= clause.char_start <= clause.char_end <= full_len):
            checks["offset_round_trip"] = False
            errors.append(
                f"clause {clause.clause_id!r} offsets ({clause.char_start}, {clause.char_end}) "
                f"out of bounds [0, {full_len}]"
            )
            continue
        actual_slice = registry.full_text[clause.char_start : clause.char_end]
        if actual_slice != clause.text:
            checks["offset_round_trip"] = False
            errors.append(
                f"clause {clause.clause_id!r} offset mismatch: "
                f"full_text[{clause.char_start}:{clause.char_end}] != clause.text"
            )

    passed = all(checks.values()) and not errors
    return ValidationReport(
        passed=passed,
        checks=checks,
        errors=errors,
        document_id=record.document_id,
        clause_count=len(registry.clauses),
        fragment_count=sum(len(c.fragments) for c in registry.clauses),
    )


def validate_contract_files(record_path: Path, registry_path: Path) -> ValidationReport:
    """Read persisted DocumentRecord + ClauseRegistry JSON files read-only and validate them."""
    raw_record = json.loads(record_path.read_text(encoding="utf-8"))
    raw_registry = json.loads(registry_path.read_text(encoding="utf-8"))
    return validate_contract_json(raw_record, raw_registry)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate persisted Track A DocumentRecord and ClauseRegistry JSON files.",
    )
    parser.add_argument("record_json", type=Path, help="Path to DocumentRecord JSON file.")
    parser.add_argument("registry_json", type=Path, help="Path to ClauseRegistry JSON file.")
    args = parser.parse_args(argv)

    if not args.record_json.is_file():
        print(f"ERROR: record file not found: {args.record_json}", file=sys.stderr)
        return 2
    if not args.registry_json.is_file():
        print(f"ERROR: registry file not found: {args.registry_json}", file=sys.stderr)
        return 2

    try:
        report = validate_contract_files(args.record_json, args.registry_json)
    except (json.JSONDecodeError, OSError) as exc:
        print(f"ERROR: failed to read JSON input: {exc}", file=sys.stderr)
        return 2

    print(
        f"document_id={report.document_id} clauses={report.clause_count} "
        f"fragments={report.fragment_count}"
    )
    for name, ok in report.checks.items():
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {name}")
    if report.passed:
        print("RESULT: PASS")
        return 0

    print(f"RESULT: FAIL ({len(report.errors)} issue(s))")
    for err in report.errors:
        print(f"  - {err}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
