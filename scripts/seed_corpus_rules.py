"""Derive baseline rules from parsed KVB policies and import into RuleStore via import_live.

Usage:
    python -m scripts.seed_corpus_rules --actor "corpus-seed"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from src.api.config import get_settings
from src.api.storage import data_path
from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.knowledge.policy_store import PolicyStore
from src.rules.evaluate import evaluate
from src.store.rules import RuleStore

REASON = (
    "baseline import: seeded from KVB published policy corpus before VINCARA OS; "
    "gates were NOT run here"
)
SKIP_FILENAMES = {
    "information-on-secured-assets-under-sarfaesi-act.pdf",
    "11-msme-loan-application-form.pdf",
}

_PROHIBIT_RE = re.compile(
    r"\b(?:shall\s+not|must\s+not|should\s+not|will\s+not|not\s+permitted|prohibited\s+from|no\s+[a-z]+\s+shall\s+be\s+levied)\b",
    re.IGNORECASE,
)
_REQUIRE_RE = re.compile(
    r"\b(?:shall|must|is\s+required\s+to|are\s+required\s+to|mandatorily|bound\s+to)\b",
    re.IGNORECASE,
)
_PERMIT_RE = re.compile(
    r"\b(?:may\s+be|is\s+permitted\s+to|are\s+permitted\s+to|entitled\s+to)\b",
    re.IGNORECASE,
)
_NON_NORMATIVE_HEADING_RE = re.compile(
    r"\b(?:preamble|table\s+of\s+contents|contents|definition|definitions|glossary|index|annexure|appendix|foreword|introduction|objective|scope|title)\b",
    re.IGNORECASE,
)

_INR_RE = re.compile(
    r"(?:Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(lakh|lakhs|crore|crores)?",
    re.IGNORECASE,
)
_PCT_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(?:%|per\s*cent|percent)", re.IGNORECASE)
_TIME_RE = re.compile(
    r"\b([0-9]+)\s*(working\s+days?|days?|months?|years?)\b", re.IGNORECASE
)


def _slug(text: str, max_len: int = 20) -> str:
    s = re.sub(r"[^A-Z0-9]+", "-", text.upper()).strip("-")
    return s[:max_len].strip("-") or "POLICY"


def _extract_threshold(text: str) -> ThresholdSpec | None:
    comp = "<="
    if re.search(r"\b(?:not\s+exceed|up\s+to|within|maximum|at\s+most|capped\s+at)\b", text, re.I):
        comp = "<="
    elif re.search(
        r"\b(?:at\s+least|minimum|not\s+less\s+than|exceeds|above|more\s+than)\b", text, re.I
    ):
        comp = ">="

    m_inr = _INR_RE.search(text)
    if m_inr:
        val = float(m_inr.group(1).replace(",", ""))
        mult = (m_inr.group(2) or "").lower()
        if mult.startswith("lakh"):
            val *= 100_000
        elif mult.startswith("crore"):
            val *= 10_000_000
        if val > 0:
            return ThresholdSpec(value=val, unit="INR", comparator=comp)

    m_pct = _PCT_RE.search(text)
    if m_pct:
        val = float(m_pct.group(1))
        if val >= 0:
            return ThresholdSpec(value=val, unit="percent", comparator=comp)

    m_time = _TIME_RE.search(text)
    if m_time:
        val = float(m_time.group(1))
        unit_raw = m_time.group(2).lower()
        unit = (
            "working_days"
            if "working" in unit_raw
            else "days"
            if "day" in unit_raw
            else "months"
            if "month" in unit_raw
            else "years"
        )
        if val > 0:
            return ThresholdSpec(value=val, unit=unit, comparator=comp)

    return None


def _derive_rule_from_clause(
    *,
    policy_name: str,
    policy_filename: str,
    document_id: str,
    clause_id: str,
    heading_path: list[str],
    text: str,
    seq: int,
) -> RuleVersion | None:
    clean = " ".join(text.split())
    if len(clean) < 60:
        return None
    heading = " / ".join(heading_path) if heading_path else policy_name
    if _NON_NORMATIVE_HEADING_RE.search(heading):
        return None

    if _PROHIBIT_RE.search(clean):
        action = "prohibit"
    elif _REQUIRE_RE.search(clean):
        action = "require"
    elif _PERMIT_RE.search(clean):
        action = "permit"
    else:
        return None

    thr = _extract_threshold(clean)
    scope_slug = _slug(policy_filename.removesuffix(".pdf").removesuffix(".PDF"), 14)
    subj_slug = _slug(heading_path[-1] if heading_path else policy_name, 16)
    rule_id = f"RULE-KVB-{scope_slug}-{subj_slug}-{seq:03d}"

    scope_val = re.sub(r"[^a-z0-9_]+", "_", policy_filename.lower().removesuffix(".pdf")).strip("_")
    if thr is not None:
        effect = f"limit_{thr.unit}"
        dsl = f"IF policy_scope == '{scope_val}' THEN {effect} = {thr.value:g}"
    else:
        effect = f"{action}_obligation"
        dsl = f"IF policy_scope == '{scope_val}' THEN {effect} = TRUE"

    subject = (heading_path[-1] if heading_path else policy_name)[:140]
    rv = RuleVersion(
        rule_id=rule_id,
        version=1,
        status=RuleStatus.DRAFT,
        description=clean[:320],
        dsl=dsl,
        action=action,
        subject=f"{policy_name}: {subject}"[:200],
        document_id=document_id,
        keywords=[w.lower() for w in re.findall(r"[A-Za-z]{4,}", subject)[:6]],
        threshold=thr,
        exceptions=[],
        linked_policy_clause=clause_id,
        created_at="",
        created_by="corpus-seed",
    )
    # Ensure DSL evaluates cleanly against a matching dict.
    dec = evaluate(rv, {"policy_scope": scope_val})
    if dec.outcome == "indeterminate":
        return None
    return rv


def seed_rules(*, actor: str, report_out: Path | None = None) -> dict[str, Any]:
    load_dotenv()
    pstore = PolicyStore(get_settings().data_dir / "policy_store")
    rstore = RuleStore(data_path("rules.sqlite3"))

    total_clauses = 0
    no_rule_clauses = 0
    skipped_docs = 0
    imported: list[str] = []
    already_present = 0

    for entry in sorted(pstore.list_policies(), key=lambda e: e.version):
        if entry.filename in SKIP_FILENAMES:
            skipped_docs += 1
            continue
        if not (pstore.has_cached_parse(entry.sha256) or pstore.has_pg_parse(entry.sha256)):
            continue
        rec, reg = pstore.load_parse(entry.sha256)
        seq = 0
        for clause in reg.clauses:
            total_clauses += 1
            rv = _derive_rule_from_clause(
                policy_name=entry.name,
                policy_filename=entry.filename,
                document_id=rec.document_id,
                clause_id=clause.clause_id,
                heading_path=clause.heading_path,
                text=clause.text,
                seq=seq + 1,
            )
            if rv is None:
                no_rule_clauses += 1
                continue
            seq += 1
            if rstore.list_versions(rv.rule_id):
                already_present += 1
                continue
            rstore.create_draft(rv, actor=actor, role="admin")
            rstore.import_live(
                rv.rule_id,
                rv.version,
                actor=actor,
                actor_role="admin",
                reason=REASON,
            )
            imported.append(f"{rv.rule_id}@{rv.version} <- {rv.linked_policy_clause}")

    summary = {
        "total_clauses_inspected": total_clauses,
        "rules_derived_and_imported": len(imported),
        "already_present": already_present,
        "clauses_producing_no_rule": no_rule_clauses,
        "skipped_non_policy_docs": skipped_docs,
        "sample_imported": imported[:15],
    }
    if report_out is not None:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        report_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--actor", default="corpus-seed")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()
    summary = seed_rules(actor=args.actor, report_out=args.report)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
