"""Reload the bank policy corpus from its born-digital text, several documents at a time.

    python -m scripts.reingest_corpus <extracted corpus dir> [--workers 6]

Titles come from manifest.csv. Documents with no text layer are skipped and named: reading them
needs OCR, and the frozen contracts cannot record an outside transcription without inventing
bounding boxes and confidences.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from src.api.config import get_settings  # noqa: E402
from src.contracts.enums import DocType  # noqa: E402
from src.knowledge.index import HybridIndex  # noqa: E402
from src.knowledge.policy_store import PolicyStore, sha256_bytes  # noqa: E402

NO_TEXT = {"certification-under-us-patriot.pdf", "kvb-corporate-cc-fair-practices-booklet.pdf"}


def store() -> PolicyStore:
    return PolicyStore(get_settings().data_dir / "policy_store")


class _CappedEmbedder:
    """Shortens only the text sent for embedding; stored clause text is left whole."""

    def __init__(self, inner, limit: int) -> None:
        self.inner, self.limit = inner, limit

    def __getattr__(self, name: str):
        return getattr(self.inner, name)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.inner.encode([t[: self.limit] for t in texts])


def parse_one(sha: str, *, layout: bool = True, embed_chars: int = 0) -> None:
    """Parse, index and save one registered document. Run in its own process."""
    if not layout:
        sys.modules["pymupdf.layout"] = None  # type: ignore[assignment]  # blocks the import
    from scripts.fast_parse import parse
    from scripts.run_pipeline import _load_embedder_from_config

    if not layout:
        # pymupdf's layout model crashes on some pages; table finding then uses its plain path.
        import pymupdf

        pymupdf._get_layout = None
    pstore = store()
    try:
        record, registry, skipped = parse(str(pstore.pdf_path(sha)))
        if not registry.clauses:
            raise ValueError("no clauses in the text layer")
        if skipped:
            note = f"pages {skipped} have image regions that were not read (no OCR was run)"
            record.warnings.append(note)
        embedder = _load_embedder_from_config()
        if embed_chars:
            embedder = _CappedEmbedder(embedder, embed_chars)
            record.warnings.append(f"embedding used at most {embed_chars} characters per clause")
        index = HybridIndex(db_path=pstore.index_path(sha), embedder=embedder, rebuild=True)
        index.add(registry, DocType.POLICY)
        pstore.save_parse(sha, record, registry, embedding_backend=index.embedding_backend)
        pstore.append_event(
            sha,
            {"stage": "done", "page": record.page_count, "status": "done",
             "detail": f"Ready — {len(registry.clauses)} clauses stored"},
        )
        print(json.dumps({"clauses": len(registry.clauses), "pages": record.page_count,
                          "unread_pages": skipped}))
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        pstore.mark_parse_error(sha, message)
        pstore.append_event(
            sha, {"stage": "error", "page": None, "status": "error", "detail": message[:300]}
        )
        raise


def load(corpus: Path, workers: int) -> None:
    rows = [
        r
        for r in csv.DictReader((corpus / "manifest.csv").open(encoding="utf-8-sig"))
        if r["status"] == "downloaded"
    ]
    pstore = store()
    queued: list[tuple[str, str]] = []
    # Registered one by one so that version numbers cannot collide.
    for row in rows:
        path = corpus / row["filename"]
        if path.name in NO_TEXT:
            print(f"SKIPPED {path.name}: no text layer", flush=True)
            continue
        data = path.read_bytes()
        sha = sha256_bytes(data)
        if sha != row["sha256"]:
            raise SystemExit(f"{path.name}: SHA-256 does not match the manifest")
        pstore.register_upload(
            data, name=row["title"].strip(), filename=path.name,
            uploaded_by="corpus-seed", make_active=True,
        )
        provenance = {
            "title": row["title"].strip(),
            "pdf_metadata_title": row["pdf_metadata_title"],
            "source_url": row["final_url"] or row["requested_url"],
            "sha256": sha,
            "page_count": int(row["page_count"]),
            "fetched_at": row["downloaded_at_ist"],
            "text_source": "native",
        }
        (pstore.policy_dir(sha) / "provenance.json").write_text(
            json.dumps(provenance, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if not pstore.has_cached_parse(sha):
            queued.append((sha, path.name))
    print(f"registered {len(queued)} documents to parse", flush=True)

    def run(item: tuple[str, str]):
        return item, subprocess.run(
            [sys.executable, "-m", "scripts.reingest_corpus", "--one", item[0]],
            capture_output=True, text=True, timeout=1800,
        )

    started, failed = time.time(), []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, item) for item in queued]
        for n, future in enumerate(as_completed(futures), 1):
            (_, name), proc = future.result()
            lines = (proc.stdout if proc.returncode == 0 else proc.stderr).strip().splitlines()
            if proc.returncode:
                failed.append(name)
            print(f"[{n}/{len(queued)}] {name}: {lines[-1][:200] if lines else proc.returncode}"
                  f"  ({time.time() - started:.0f}s)", flush=True)
    print(f"done: {len(queued) - len(failed)} loaded, {len(failed)} failed {failed}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("corpus", nargs="?", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--one", help="internal: parse one registered document")
    ap.add_argument("--no-layout", action="store_true", help="with --one")
    ap.add_argument("--embed-chars", type=int, default=0, help="with --one")
    args = ap.parse_args()
    if args.one:
        parse_one(args.one, layout=not args.no_layout, embed_chars=args.embed_chars)
    elif args.corpus:
        load(args.corpus, args.workers)
    else:
        ap.error("give the extracted corpus directory")


if __name__ == "__main__":
    main()
