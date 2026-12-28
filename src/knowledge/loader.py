import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.agents.a1_extractor import AllObligationsInvalidError, QuarantinedObligation
from src.audit.c6 import AuditEvent
from src.checks.c1_grounding import ground
from src.checks.c5_diff import NormalisedForm, obligation_to_normalised
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.contracts.errors import AgentError, DocIntelError
from src.contracts.obligation import Obligation


def load_policy(
    pdf_path: str,
    *,
    audit_log: Any | None = None,
    trace_id: str | None = None,
) -> tuple[DocumentRecord, ClauseRegistry]:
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

    if audit_log is not None and trace_id:
        try:
            from src.docintel.api import track_a_audit_context
        except ImportError:
            track_a_audit_context = None
        if track_a_audit_context is not None:
            with track_a_audit_context(audit_log, trace_id):
                result = process_document(pdf_path, DocType.POLICY)
        else:
            result = process_document(pdf_path, DocType.POLICY)
    else:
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


def prompt_version(extractor: Any) -> str:
    """Stable hash of extractor system prompt used in negative-cache keys."""
    return hashlib.sha256(getattr(extractor, "_system_prompt", "").encode("utf-8")).hexdigest()[:12]


def empty_clause_key(clause_text: str, prompt_ver: str) -> str:
    """Negative-cache key matching scripts/run_pipeline.py."""
    csha = hashlib.sha256(clause_text.encode("utf-8")).hexdigest()[:16]
    return f"{csha}:{prompt_ver}"


def _run_extractor_batch(extractor: Any, batch: list[Clause], *, allow_json_retry: bool) -> Any:
    try:
        params = inspect.signature(extractor.run).parameters
    except (TypeError, ValueError):
        params = {}
    if "retry_on_invalid_json" in params:
        return extractor.run(batch, retry_on_invalid_json=allow_json_retry)
    return extractor.run(batch)


def _is_truncation_or_json_error(exc: Exception) -> bool:
    if isinstance(exc, ValueError):
        return True
    if not isinstance(exc, AgentError):
        return False
    msg = str(exc).lower()
    return any(tok in msg for tok in ("json", "eof", "schema", "validation", "truncat"))


def extract_policy_forms(
    registry: ClauseRegistry,
    extractor: Any,
    *,
    audit_log: Any | None = None,
    trace_id: str = "policy",
    batch_size: int = 4,
    quarantined_out: list[QuarantinedObligation] | None = None,
    failed_out: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, NormalisedForm], list[dict[str, Any]]]:
    """Normalise a bank policy ClauseRegistry into C5 NormalisedForm keyed by clause_id.

    Reuses A1Extractor and C1 quote grounding rather than building a parallel extractor.
    Clauses are batched; on invalid/truncated JSON a multi-clause batch splits (4->2->1)
    before retrying, and a single clause that still fails is recorded rather than aborting
    the whole run.
    """
    if hasattr(extractor, "consume_quarantined"):
        extractor.consume_quarantined()

    extracted = []
    quarantined_batches: list[QuarantinedObligation] = []
    failed_clauses: list[dict[str, Any]] = []

    def _collect_quarantined() -> None:
        if hasattr(extractor, "consume_quarantined"):
            quarantined_batches.extend(extractor.consume_quarantined())

    def _process(batch: list[Clause]) -> None:
        if not batch:
            return
        try:
            # Split multi-clause batches before doing a schema repair retry.
            extracted.extend(
                _run_extractor_batch(extractor, batch, allow_json_retry=len(batch) == 1)
            )
            _collect_quarantined()
        except AllObligationsInvalidError as exc:
            _collect_quarantined()
            seen_q = {
                (q.agent, q.clause_id, str(q.raw_action), q.quote) for q in quarantined_batches
            }
            for q in exc.quarantined:
                k = (q.agent, q.clause_id, str(q.raw_action), q.quote)
                if k not in seen_q:
                    seen_q.add(k)
                    quarantined_batches.append(q)
        except Exception as exc:
            _collect_quarantined()
            if not _is_truncation_or_json_error(exc):
                raise
            if len(batch) > 1:
                mid = max(1, len(batch) // 2)
                _process(batch[:mid])
                _process(batch[mid:])
                return
            rec = {
                "clause_id": batch[0].clause_id,
                "reason": "a1_truncation_or_invalid_json",
                "error_type": type(exc).__name__,
                "error": str(exc)[:300],
            }
            failed_clauses.append(rec)
            if audit_log is not None:
                audit_log.append(
                    AuditEvent(
                        trace_id=trace_id,
                        actor="POLICY_EXTRACT",
                        action="policy_clause_failed",
                        outcome="failed",
                        payload=rec,
                    )
                )

    step = max(1, batch_size)
    for i in range(0, len(registry.clauses), step):
        _process(registry.clauses[i : i + step])

    forms: dict[str, NormalisedForm] = {}
    rejected: list[dict[str, Any]] = []
    if failed_out is not None:
        failed_out.extend(failed_clauses)
    rejected.extend(failed_clauses)
    seen_q_final: set[tuple[str, str, str, str]] = set()
    for q in quarantined_batches:
        key = (q.agent, q.clause_id, str(q.raw_action), q.quote)
        if key in seen_q_final:
            continue
        seen_q_final.add(key)
        pq = q.model_copy(update={"agent": "policy"})
        if quarantined_out is not None:
            quarantined_out.append(pq)
        rejected.append(
            {
                "clause_id": pq.clause_id,
                "quote": pq.quote,
                "raw_action": pq.raw_action,
                "reason": "quarantined_schema",
                "error": pq.error,
                "raw_item": pq.raw_item,
            }
        )
        if audit_log is not None:
            audit_log.append(
                AuditEvent(
                    trace_id=trace_id,
                    actor="POLICY_EXTRACT",
                    action="quarantine_obligation",
                    outcome="quarantined",
                    payload={
                        "clause_id": pq.clause_id,
                        "raw_action": pq.raw_action,
                        "quote": pq.quote,
                        "error": pq.error,
                    },
                )
            )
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
