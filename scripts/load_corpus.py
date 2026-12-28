"""Load the KVB policy PDFs into the policy store without this project's OCR.

    python -m scripts.load_corpus <corpus> --transcripts <dir> --check
    python -m scripts.load_corpus <corpus> --transcripts <dir> --expect-host 127.0.0.1

--check touches no database. It lists the pages nobody has read yet and saves their pictures.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# These titles are wrong in manifest.csv: they came from a reused Word template.
TITLES = {
    "policy-on-co-lending-to-priority-sector.pdf": "Policy on Co-lending to Priority Sector",
    "policy-on-co-lending-for-priority-sector-2023-website.pdf": (
        "Policy on Co-lending for Priority Sector 2023"
    ),
    "credit-card-policy-retail-2022.pdf": "Credit Card Policy - Retail 2022",
    "grievance-redressal-policy.pdf": "Grievance Redressal Policy",
    "rights-of-depositors.pdf": "Rights of Depositors",
    "policy-on-deposits.pdf": "Policy on Deposits",
    "service-charges.pdf": "Service Charges",
    "collection-of-debts.pdf": "Policy on Collection of Debts",
    "citizen-charter-for-forex-transaction.pdf": "Citizen Charter for Forex Transaction",
    "kvb-corporate-cc-fair-practices-booklet.pdf": (
        "KVB Corporate Credit Card Fair Practices Booklet"
    ),
    "handbook-on-sanction-of-export-credit.pdf": "Handbook on Sanction of Export Credit",
}


def rows(corpus: Path) -> list[dict[str, str]]:
    from src.knowledge.policy_store import sha256_file

    with (corpus / "manifest.csv").open(encoding="utf-8-sig", newline="") as fh:
        out = [r for r in csv.DictReader(fh) if r["status"] == "downloaded"]
    for r in out:
        if sha256_file(corpus / r["filename"]) != r["sha256"]:
            raise SystemExit(f"STOP: {r['filename']} is not the file the manifest describes")
    return out


def check(corpus: Path, transcripts: Path, only: str | None) -> int:
    import pymupdf

    from scripts.external_reader import parse

    left = 0
    for r in rows(corpus):
        path = corpus / r["filename"]
        if only and path.name != only:
            continue
        _, registry, unread = parse(str(path), transcripts / f"{path.stem}.json")
        left += len(unread)
        print(f"{path.name}: {len(registry.clauses)} clauses, pages not read: {unread}")
        with pymupdf.open(path) as doc:
            for n in unread:
                picture = transcripts / "pictures" / f"{path.stem}-p{n:03d}.png"
                picture.parent.mkdir(parents=True, exist_ok=True)
                doc[n - 1].get_pixmap(dpi=200).save(picture)
    print(f"pages still to read: {left}")
    return 0


def load(corpus: Path, transcripts: Path, only: str | None) -> int:
    from scripts.external_reader import ENGINE, parse
    from scripts.run_pipeline import _load_embedder_from_config
    from src.api.config import get_settings
    from src.contracts.enums import DocType
    from src.db.stores.factory import get_stores
    from src.knowledge.index import HybridIndex
    from src.knowledge.policy_store import PolicyStore

    store, failed = PolicyStore(get_settings().data_dir / "policy_store"), []
    for r in rows(corpus):
        path = corpus / r["filename"]
        if only and path.name != only:
            continue
        title = TITLES.get(path.name, " ".join(r["title"].split()))
        entry, _ = store.register_upload(
            path.read_bytes(), name=title, filename=path.name, uploaded_by="corpus-seed"
        )
        sha = entry.sha256
        if store.has_pg_parse(sha):
            print(f"{path.name}: already in the database")
            continue
        try:
            record, registry, unread = parse(
                str(store.pdf_path(sha)), transcripts / f"{path.stem}.json"
            )
            if not registry.clauses:
                raise ValueError("no clauses were found")
            if unread:
                record.warnings.append(f"pages {unread} have areas that nobody read")
            index = HybridIndex(
                db_path=store.index_path(sha), embedder=_load_embedder_from_config(), rebuild=True
            )
            index.add(registry, DocType.POLICY)
            index.close()
            # HybridIndex hides a failed vector write, so count what really arrived.
            ids = list({c.clause_id for c in registry.clauses})
            arrived = max(
                get_stores().embeddings.model_aliases_for_sources("policy", ids).values(),
                default=0,
            )
            if arrived < len(ids):
                raise ValueError(f"only {arrived} of {len(ids)} vectors reached the database")
            outside = sorted(
                {f.page for c in registry.clauses for f in c.fragments if f.ocr_engine == ENGINE}
            )
            provenance = {
                "title": title,
                "pdf_metadata_title": r["pdf_metadata_title"],
                "source_url": r["final_url"] or r["requested_url"],
                "sha256": sha,
                "page_count": int(r["page_count"]),
                "fetched_at": r["downloaded_at_ist"],
                "pages_read_by_outside_ocr": outside,
                "pages_with_unread_areas": unread,
            }
            (store.policy_dir(sha) / "provenance.json").write_text(
                json.dumps(provenance, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            store.save_parse(sha, record, registry, embedding_backend=index.embedding_backend)
            print(f"{path.name}: {len(registry.clauses)} clauses, outside OCR on {outside}")
        except Exception as exc:
            store.mark_parse_error(sha, f"{type(exc).__name__}: {exc}")
            failed.append(path.name)
            print(f"FAILED {path.name}: {type(exc).__name__}: {exc}")
    print(f"failed: {failed or 'none'}")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corpus", type=Path)
    ap.add_argument("--transcripts", type=Path, required=True)
    ap.add_argument("--only", help="one PDF file name")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--expect-host", help="the database host you mean to write to")
    ap.add_argument("--no-layout", action="store_true", help="if a page crashes the PDF reader")
    args = ap.parse_args()
    if args.no_layout:
        sys.modules["pymupdf.layout"] = None  # type: ignore[assignment]
        import pymupdf

        pymupdf._get_layout = None
    if args.check:
        return check(args.corpus, args.transcripts, args.only)

    from psycopg.conninfo import conninfo_to_dict

    from src.db.connection import is_postgres, normalize_pg_url

    url = os.environ.get("DATABASE_URL", "")
    if not is_postgres(url) or not args.expect_host:
        print("STOP: needs a Postgres DATABASE_URL and --expect-host")
        return 1
    if conninfo_to_dict(normalize_pg_url(url)).get("host") != args.expect_host:
        print("STOP: DATABASE_URL points to a different host than --expect-host")
        return 1
    return load(args.corpus, args.transcripts, args.only)


if __name__ == "__main__":
    raise SystemExit(main())
