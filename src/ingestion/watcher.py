import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pymupdf
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.contracts.errors import DocIntelError
from src.ingestion.config import IngestionSettings
from src.ingestion.feed import FeedItem, poll_with_raw
from src.ingestion.fetch import fetch_notification_page, get_with_retry, make_client
from src.ingestion.models import Base, DeadLetterRow, IngestionRunRow
from src.ingestion.queue import enqueue
from src.ingestion.relation import resolve
from src.ingestion.store import (
    derive_manual_document_id,
    ensure_documents_schema,
    get_by_sha256,
    has_sha256,
    list_known_records,
    put_object,
    save_record,
)
from src.ingestion.validate import sha256, validate_pdf


@dataclass(frozen=True)
class IngestionRunSummary:
    """Summary counters and watermark returned by one watcher run."""

    run_id: int
    found: int
    new: int
    failed: int
    status: str
    watermark_pubdate: datetime | None


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-") or "doc"


def _open_session(settings: IngestionSettings) -> tuple[Session, object]:
    if settings.database_url.startswith("sqlite:///"):
        db_file = Path(settings.database_url.removeprefix("sqlite:///"))
        db_file.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    ensure_documents_schema(engine)
    return Session(engine), engine


def _last_watermark(session: Session) -> datetime | None:
    stmt = (
        select(IngestionRunRow.watermark_pubdate)
        .where(IngestionRunRow.status.in_(("completed", "completed_with_errors")))
        .where(IngestionRunRow.watermark_pubdate.is_not(None))
        .order_by(IngestionRunRow.id.desc())
        .limit(1)
    )
    return _as_utc(session.scalar(stmt))


def _derive_document_id(item: FeedItem, digest: str) -> str:
    if item.circular_no:
        return item.circular_no
    if item.notification_id:
        return f"RBI-NOTIF-{item.notification_id}"
    return f"RBI-{digest[:12]}"


_NON_TITLE_LINE_RE = re.compile(
    r"^(?:www\.|https?://|_+|\(?updated\s+as\s+on|page\s+\d+\s+of\s+\d+|"
    r"classification\s*\||rb[i1l]/|.*?\b(?:fidd|dor|dbr|dnbr|rpcd)\.[a-z]+.*?\d+/\d+|"
    r"the\s+chairman|all\s+(?:scheduled|urban|commercial)|\(excluding\s+|madam/dear\s+sir|"
    r"to,?$)",
    flags=re.IGNORECASE,
)
_MONTH_ONLY_OR_DATE_RE = re.compile(
    r"^(?:(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+(?:\d{1,2},\s*\d{4}|[-–—]\s*\d{4}))$",
    flags=re.IGNORECASE,
)


def _pick_opening_title(page1_text: str) -> str | None:
    lines = [" ".join(ln.split()) for ln in page1_text.splitlines() if ln.strip()]
    for idx, line in enumerate(lines):
        banner_clean = line.strip(" _-–—").upper()
        if len(line) < 10 or banner_clean == "RESERVE BANK OF INDIA":
            continue
        if _NON_TITLE_LINE_RE.match(line) or _MONTH_ONLY_OR_DATE_RE.match(line):
            continue
        ascii_letters = sum(1 for ch in line if ch.isascii() and ch.isalpha())
        if ascii_letters < 6:
            continue
        if idx + 1 < len(lines):
            nxt = lines[idx + 1]
            if (
                re.match(r"^(?:Directions|Sector|Amendment)\b", nxt, flags=re.IGNORECASE)
                and len(nxt) <= 45
            ):
                return f"{line} {nxt}".strip()
        return line
    return None


def _extract_pdf_text_and_title(body: bytes) -> tuple[str, str | None]:
    """Extract stripped PDF body text and opening title after SHA-256 deduplication."""
    from src.docintel.layout import extract_native_fragments_with_styles
    from src.docintel.merge import join_text, strip_running_headers

    try:
        doc = pymupdf.open(stream=body, filetype="pdf")
    except Exception:
        return "", None
    try:
        if not doc.is_pdf or doc.page_count == 0:
            return "", None
        raw_pages = []
        page_heights: dict[int, float] = {}
        for idx, page in enumerate(doc, start=1):
            page_heights[idx] = float(page.rect.height)
            frags, _ = extract_native_fragments_with_styles(page)
            raw_pages.append(frags)
        stripped_pages = strip_running_headers(raw_pages, page_heights=page_heights)
        page_texts = [
            "\n".join(f.text.strip() for f in p if f.text.strip()) for p in stripped_pages
        ]
        full_text = join_text(f for p in stripped_pages for f in p)
        meta_title = str((doc.metadata or {}).get("title", "")).strip()
        title = meta_title or (_pick_opening_title(page_texts[0]) if page_texts else None)
        return full_text, title
    finally:
        doc.close()


def run_once(
    session: Session | None = None,
    settings: IngestionSettings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> IngestionRunSummary:
    """Poll RBI RSS once, fetch/validate/store new PDFs, update watermark, and enqueue."""
    cfg = settings or IngestionSettings()
    owns_session = session is None
    engine = None
    if session is None:
        session, engine = _open_session(cfg)

    started_at = datetime.now(UTC)
    run_row = IngestionRunRow(started_at=started_at, status="running", found=0, new=0, failed=0)
    session.add(run_row)
    session.commit()
    session.refresh(run_row)

    last_wm = _last_watermark(session)
    max_pubdate = last_wm
    found = 0
    new_count = 0
    failed = 0

    try:
        with make_client(
            user_agent=cfg.user_agent,
            delay_seconds=cfg.request_delay_seconds,
            timeout=cfg.request_timeout_seconds,
            transport=transport,
        ) as client:
            rss_resp = get_with_retry(
                client,
                cfg.feed_url,
                max_attempts=cfg.max_retries,
                sleep_fn=sleep_fn,
            )
            items, raw_rss = poll_with_raw(xml_bytes=rss_resp.content)
            found = len(items)

            known_records = list_known_records(session)
            candidates: list[FeedItem] = []
            for item in items:
                pub = _as_utc(item.pub_date)
                if last_wm is not None and pub is not None and pub < last_wm:
                    continue
                candidates.append(item)

            run_tag = started_at.strftime("%Y%m%dT%H%M%SZ")
            rss_path = put_object(
                cfg.storage_dir,
                f"snapshots/rss_{run_tag}_{run_row.id}.xml",
                raw_rss,
            )

            for item in candidates:
                pub = _as_utc(item.pub_date)
                try:
                    html_bytes, pdf_url = fetch_notification_page(
                        client,
                        item.link,
                        max_attempts=cfg.max_retries,
                        sleep_fn=sleep_fn,
                    )
                    if not pdf_url:
                        raise DocIntelError(
                            "fetch",
                            f"no PDF attachment link found on notification page {item.link}",
                        )

                    pdf_resp = get_with_retry(
                        client,
                        pdf_url,
                        max_attempts=cfg.max_retries,
                        sleep_fn=sleep_fn,
                    )
                    body = pdf_resp.content
                    validate_pdf(
                        body,
                        content_type=pdf_resp.headers.get("content-type", ""),
                        min_bytes=cfg.min_pdf_bytes,
                    )

                    digest = sha256(body)
                    # Gate 4: deduplicate by SHA-256 BEFORE any PDF parsing.
                    if has_sha256(session, digest):
                        if pub is not None and (max_pubdate is None or pub > max_pubdate):
                            max_pubdate = pub
                        continue

                    doc_id = _derive_document_id(item, digest)
                    slug = _slug(doc_id)
                    pdf_stored = put_object(
                        cfg.storage_dir,
                        f"pdfs/{slug}/{digest[:12]}.pdf",
                        body,
                    )
                    html_stored = put_object(
                        cfg.storage_dir,
                        f"snapshots/{slug}/page_{item.notification_id or digest[:8]}.html",
                        html_bytes,
                    )

                    body_text, extracted_title = _extract_pdf_text_and_title(body)
                    persisted_known = list_known_records(session)
                    relation, relates_to = resolve(item, persisted_known, body_text=body_text)
                    record = DocumentRecord(
                        document_id=doc_id,
                        doc_type=DocType.CIRCULAR,
                        circular_no=item.circular_no,
                        dept_code=item.dept_code,
                        title=item.title or extracted_title or doc_id,
                        issue_date=pub.date() if pub else None,
                        effective_date=None,
                        source_url=pdf_url,
                        pdf_sha256=digest,
                        storage_path=str(pdf_stored),
                        relation=relation,
                        relates_to=relates_to,
                        page_count=0,
                        ocr_page_count=0,
                        is_scanned_doc=False,
                        ingested_at=datetime.now(UTC),
                    )
                    save_record(
                        session,
                        record,
                        rss_snapshot_path=str(rss_path),
                        page_html_path=str(html_stored),
                    )
                    enqueue(session, doc_id, str(pdf_stored), DocType.CIRCULAR)
                    known_records.append(record)
                    new_count += 1
                    if pub is not None and (max_pubdate is None or pub > max_pubdate):
                        max_pubdate = pub

                except (httpx.HTTPError, DocIntelError, OSError) as exc:
                    failed += 1
                    session.add(
                        DeadLetterRow(
                            source_url=item.link,
                            circular_no=item.circular_no,
                            title=item.title,
                            attempts=cfg.max_retries,
                            error=str(exc),
                        )
                    )
                    session.commit()

        status = "completed" if failed == 0 else "completed_with_errors"
    except Exception:
        status = "failed"
        run_row.found = found
        run_row.new = new_count
        run_row.failed = failed
        run_row.status = status
        run_row.finished_at = datetime.now(UTC)
        session.commit()
        raise
    else:
        run_row.found = found
        run_row.new = new_count
        run_row.failed = failed
        run_row.status = status
        run_row.watermark_pubdate = max_pubdate
        run_row.finished_at = datetime.now(UTC)
        session.commit()
        return IngestionRunSummary(
            run_id=run_row.id,
            found=found,
            new=new_count,
            failed=failed,
            status=status,
            watermark_pubdate=max_pubdate,
        )
    finally:
        if owns_session:
            session.close()
            if engine is not None:
                engine.dispose()


def ingest_manual_pdf(
    pdf_path: str | Path,
    doc_type: DocType,
    title: str | None = None,
    session: Session | None = None,
    storage_dir: Path | None = None,
) -> DocumentRecord:
    """First-class offline manual PDF upload path; validates and dedups before parsing."""
    path = Path(pdf_path)
    if not path.is_file():
        raise DocIntelError("validate", f"manual upload file not found: {path}")

    body = path.read_bytes()
    validate_pdf(body, content_type=None)
    digest = sha256(body)

    cfg = IngestionSettings()
    target_storage = storage_dir or cfg.storage_dir
    owns_session = session is None
    engine = None
    if session is None:
        session, engine = _open_session(cfg)

    try:
        existing = get_by_sha256(session, digest)
        if existing is not None:
            return existing

        body_text, extracted_title = _extract_pdf_text_and_title(body)
        known = list_known_records(session)
        relation, relates_to = resolve(None, known, body_text=body_text)

        doc_id = derive_manual_document_id(path, digest)
        stored = put_object(target_storage, f"manual/{digest[:12]}_{path.name}", body)
        record = DocumentRecord(
            document_id=doc_id,
            doc_type=doc_type,
            circular_no=None,
            dept_code=None,
            title=title or extracted_title or path.stem,
            issue_date=None,
            effective_date=None,
            source_url=None,
            pdf_sha256=digest,
            storage_path=str(stored),
            relation=relation,
            relates_to=relates_to,
            page_count=0,
            ocr_page_count=0,
            is_scanned_doc=False,
            ingested_at=datetime.now(UTC),
        )
        save_record(session, record)
        enqueue(session, doc_id, str(stored), doc_type)
        return record
    finally:
        if owns_session:
            session.close()
            if engine is not None:
                engine.dispose()
