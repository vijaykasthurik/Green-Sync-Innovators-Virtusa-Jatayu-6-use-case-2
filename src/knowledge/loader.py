import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.checks.c1_grounding import ground
from src.checks.c5_diff import NormalisedForm, obligation_to_normalised
from src.contracts.clause import ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.contracts.errors import DocIntelError
from src.contracts.obligation import Obligation


def load_policy(pdf_path: str) -> tuple[DocumentRecord, ClauseRegistry]:
    """Load a bank policy PDF exclusively through Track A's src.docintel.api.process_document.

    Validates returned objects against the frozen Pydantic v2 contract types without
    modifying Track A or creating any synthetic fallback when Track A is unavailable
    or fails.
    """
    try:
        from src.docintel.api import process_document
    except ImportError as exc:
        raise DocIntelError(
            "layer2_unavailable",
            "Track A src.docintel.api.process_document is not yet available in this repository.",
        ) from exc

    result = process_document(pdf_path, DocType.POLICY)
    if not isinstance(result, tuple) or len(result) != 2:
        raise DocIntelError(
            "contract_validation_failed",
            "process_document() must return a 2-tuple of (DocumentRecord, ClauseRegistry).",
        )

    raw_record, raw_registry = result
    try:
        record = (
            raw_record
            if isinstance(raw_record, DocumentRecord)
            else DocumentRecord.model_validate(raw_record)
        )
        registry = (
            raw_registry
            if isinstance(raw_registry, ClauseRegistry)
            else ClauseRegistry.model_validate(raw_registry)
        )
    except ValidationError as exc:
        raise DocIntelError(
            "contract_validation_failed",
            f"process_document() returned contract-incompatible output: {exc}",
        ) from exc

    if record.doc_type != DocType.POLICY:
        raise DocIntelError(
            "contract_validation_failed",
            f"Expected DocType.POLICY from process_document(), got {record.doc_type!r}.",
        )

    return record, registry


def load_active_obligations(path: str | Path) -> list[Obligation]:
    """Load active/legacy obligations using only Amendment 1 authorised mappings.

    Authorised mappings:
    - T4: ``confidence`` -> ``min_confidence`` (when ``min_confidence`` is absent).
    - T3: missing ``verified_by`` on legacy human-entered records -> ``"human"``
      (never fabricates ``"maker_checker"``).
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw.get("obligations", []) if isinstance(raw, dict) else raw
    out: list[Obligation] = []
    for item in items:
        d = dict(item)
        if "confidence" in d and "min_confidence" not in d:
            d["min_confidence"] = d.pop("confidence")
        if "verified_by" not in d or d["verified_by"] is None:
            d["verified_by"] = "human"
        out.append(Obligation.model_validate(d))
    return out


def extract_policy_forms(
    registry: ClauseRegistry,
    extractor: Any,
    *,
    audit_log: Any | None = None,
    trace_id: str = "policy",
    batch_size: int = 4,
) -> tuple[dict[str, NormalisedForm], list[dict[str, Any]]]:
    """Normalise a bank policy ClauseRegistry into C5 NormalisedForm keyed by clause_id.

    Reuses A1Extractor and C1 quote grounding rather than building a parallel extractor.
    Clauses are batched so full real-world multi-page policies never overflow a single prompt.
    """
    extracted = []
    for i in range(0, len(registry.clauses), max(1, batch_size)):
        batch = registry.clauses[i : i + max(1, batch_size)]
        if batch:
            extracted.extend(extractor.run(batch))
    forms: dict[str, NormalisedForm] = {}
    rejected: list[dict[str, Any]] = []
    for idx, item in enumerate(extracted, start=1):
        g = ground(item.quote, registry, audit_log=audit_log, trace_id=trace_id, agent="a1")
        if not g.grounded:
            rejected.append({"clause_id": item.clause_id, "quote": item.quote, "reason": g.reason})
            continue
        cid = g.clause_id or item.clause_id
        ob = Obligation(
            obligation_id=f"{trace_id}::pol-{idx}",
            version=1,
            document_id=registry.document_id,
            clause_id=cid,
            quote=item.quote,
            subject=item.subject,
            action=item.action,
            condition=item.condition,
            threshold=item.threshold,
            exceptions=item.exceptions,
            effective_date=item.effective_date,
            model_used=getattr(item, "model_used", ""),
        )
        forms.setdefault(cid, obligation_to_normalised(ob))
    return forms, rejected
