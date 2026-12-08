import json
import re
from datetime import UTC, date
from pathlib import Path

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.ingestion.models import DocumentRow


def derive_manual_document_id(pdf_path: str | Path, pdf_sha256: str) -> str:
    """Derive deterministic Layer 1 document_id purely from path and SHA-256 before text reads."""
    stem = Path(pdf_path).stem
    slug = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").upper() or "DOCUMENT"
    return f"{slug}-{pdf_sha256[:8]}"


def put_object(storage_dir: Path, key: str, data: bytes) -> Path:
    """Write raw bytes to storage_dir/key, creating parent directories safely."""
    dest = storage_dir / key
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("dept_ref", "VARCHAR(128)"),
    ("issue_date_precision", "VARCHAR(16)"),
    ("issue_date_source_text", "TEXT"),
    ("failed_page_count", "INTEGER NOT NULL DEFAULT 0"),
    ("failed_pages_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("warnings_json", "TEXT NOT NULL DEFAULT '[]'"),
)


def _serialize_issue_date(value: date | str | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, date) else value


def _deserialize_issue_date(raw: date | str | None) -> date | str | None:
    if raw is None or isinstance(raw, date):
        return raw
    txt = raw.strip()
    if not txt:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", txt):
        return date.fromisoformat(txt)
    return txt


def ensure_documents_schema(engine: Engine) -> None:
    """Apply backward-compatible additive column migrations to an existing documents table."""
    insp = sa_inspect(engine)
    if not insp.has_table("documents"):
        return
    existing = {col["name"] for col in insp.get_columns("documents")}
    missing = [(col, ddl) for col, ddl in _MIGRATIONS if col not in existing]
    if not missing:
        return
    with engine.begin() as conn:
        for col, ddl in missing:
            conn.execute(text(f"ALTER TABLE documents ADD COLUMN {col} {ddl}"))


def _row_to_record(row: DocumentRow) -> DocumentRecord:
    ingested_at = row.ingested_at
    if ingested_at.tzinfo is None:
        ingested_at = ingested_at.replace(tzinfo=UTC)
    return DocumentRecord(
        document_id=row.document_id,
        doc_type=DocType(row.doc_type),
        circular_no=row.circular_no,
        dept_code=row.dept_code,
        dept_ref=getattr(row, "dept_ref", None),
        title=row.title,
        issue_date=_deserialize_issue_date(row.issue_date),
        issue_date_precision=getattr(row, "issue_date_precision", None),
        issue_date_source_text=getattr(row, "issue_date_source_text", None),
        effective_date=row.effective_date,
        source_url=row.source_url,
        pdf_sha256=row.pdf_sha256,
        storage_path=row.storage_path,
        relation=RelationKind(row.relation),
        relates_to=list(json.loads(row.relates_to_json)),
        page_count=row.page_count,
        ocr_page_count=row.ocr_page_count,
        is_scanned_doc=row.is_scanned_doc,
        failed_page_count=getattr(row, "failed_page_count", 0) or 0,
        failed_pages=list(json.loads(getattr(row, "failed_pages_json", "[]") or "[]")),
        warnings=list(json.loads(getattr(row, "warnings_json", "[]") or "[]")),
        ingested_at=ingested_at,
    )


def has_sha256(session: Session, pdf_sha256: str) -> bool:
    """Return True if a document with pdf_sha256 is already stored."""
    stmt = select(DocumentRow.document_id).where(DocumentRow.pdf_sha256 == pdf_sha256)
    return session.scalar(stmt) is not None


def get_by_sha256(session: Session, pdf_sha256: str) -> DocumentRecord | None:
    """Return existing DocumentRecord matching pdf_sha256, or None."""
    row = session.scalar(select(DocumentRow).where(DocumentRow.pdf_sha256 == pdf_sha256))
    return _row_to_record(row) if row is not None else None


def list_known_records(session: Session) -> list[DocumentRecord]:
    """Load all persisted DocumentRecords for relationship resolution."""
    rows = session.scalars(select(DocumentRow)).all()
    return [_row_to_record(row) for row in rows]


def save_record(
    session: Session,
    record: DocumentRecord,
    rss_snapshot_path: str | None = None,
    page_html_path: str | None = None,
) -> DocumentRow:
    """Persist DocumentRecord and retire superseded prior documents when applicable."""
    row = DocumentRow(
        document_id=record.document_id,
        doc_type=record.doc_type.value,
        circular_no=record.circular_no,
        dept_code=record.dept_code,
        dept_ref=record.dept_ref,
        title=record.title,
        issue_date=_serialize_issue_date(record.issue_date),
        issue_date_precision=record.issue_date_precision,
        issue_date_source_text=record.issue_date_source_text,
        effective_date=record.effective_date,
        source_url=record.source_url,
        pdf_sha256=record.pdf_sha256,
        storage_path=record.storage_path,
        relation=record.relation.value,
        relates_to_json=json.dumps(record.relates_to),
        page_count=record.page_count,
        ocr_page_count=record.ocr_page_count,
        is_scanned_doc=record.is_scanned_doc,
        failed_page_count=record.failed_page_count,
        failed_pages_json=json.dumps(record.failed_pages),
        warnings_json=json.dumps(record.warnings),
        ingested_at=record.ingested_at,
        rss_snapshot_path=rss_snapshot_path,
        page_html_path=page_html_path,
    )
    merged = session.merge(row)

    if record.relation is RelationKind.SUPERSEDING and record.relates_to:
        for prior_id in record.relates_to:
            prior = session.get(DocumentRow, prior_id)
            if prior is not None:
                prior.retired_by = record.document_id

    session.commit()
    return merged
