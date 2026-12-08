"""Generate Track A registry and ContextPack JSON fixtures for Track B (Milestone M2).

Usage:
    python -m scripts.susai_make_fixtures
"""

from __future__ import annotations

from pathlib import Path

from src.contracts.enums import DocType
from src.docintel.api import build_context_pack, process_document

_FIXTURES = Path("tests/fixtures")
_PDFS = _FIXTURES / "pdfs"
_REGISTRIES = _FIXTURES / "registries"
_PACKS = _FIXTURES / "packs"


def main() -> int:
    _REGISTRIES.mkdir(parents=True, exist_ok=True)
    _PACKS.mkdir(parents=True, exist_ok=True)

    kvb_pdf = _PDFS / "kvb_msme_policy.pdf"
    kvb_record, kvb_registry = process_document(str(kvb_pdf), DocType.POLICY)
    kvb_out = _REGISTRIES / "kvb_msme_policy.registry.json"
    kvb_out.write_text(kvb_registry.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(
        f"[KVB] pages={kvb_record.page_count} ocr={kvb_record.ocr_page_count} "
        f"clauses={len(kvb_registry.clauses)} bytes={kvb_out.stat().st_size} -> {kvb_out}"
    )

    rbi_pdf = _PDFS / "rbi_prepayment_charges.pdf"
    rbi_record, rbi_registry = process_document(str(rbi_pdf), DocType.CIRCULAR)
    rbi_out = _REGISTRIES / "rbi_prepayment_charges.registry.json"
    rbi_out.write_text(rbi_registry.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(
        f"[RBI] doc_id={rbi_record.document_id} pages={rbi_record.page_count} "
        f"ocr={rbi_record.ocr_page_count} clauses={len(rbi_registry.clauses)} "
        f"bytes={rbi_out.stat().st_size} -> {rbi_out}"
    )

    prepay_clauses = [
        c.clause_id
        for c in rbi_registry.clauses
        if c.page_start >= 104 and "pre-payment" in c.text.lower()
    ][:3]
    if not prepay_clauses and rbi_registry.clauses:
        prepay_clauses = [rbi_registry.clauses[0].clause_id]

    pack = build_context_pack(rbi_registry, prepay_clauses).model_copy(
        update={"pack_id": "CP-rbi-prepayment-0001"}
    )
    pack_out = _PACKS / "CP-rbi-prepayment-0001.json"
    pack_out.write_text(pack.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(
        f"[PACK] pack_id={pack.pack_id} targets={len(pack.target_clauses)} "
        f"neighbours={len(pack.neighbour_clauses)} terms={len(pack.defined_terms)} "
        f"bytes={pack_out.stat().st_size} -> {pack_out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
