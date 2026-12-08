from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for Layer 1 intake persistence."""


class DocumentRow(Base):
    """Persisted metadata and snapshot pointers for an ingested regulatory document."""

    __tablename__ = "documents"

    document_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    circular_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dept_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dept_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    issue_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    issue_date_precision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    issue_date_source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    relation: Mapped[str] = mapped_column(String(32), nullable=False)
    relates_to_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ocr_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_scanned_doc: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failed_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_pages_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    rss_snapshot_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_html_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    retired_by: Mapped[str | None] = mapped_column(String(128), nullable=True)


class IngestionRunRow(Base):
    """Run telemetry and catch-up watermark for Layer 1 RSS polling."""

    __tablename__ = "ingestion_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    watermark_pubdate: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class JobQueueRow(Base):
    """Persistent job queue decoupling Layer 1 intake from Layer 2 processing."""

    __tablename__ = "job_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    pdf_path: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeadLetterRow(Base):
    """Dead-letter record for feed items that exhausted retry backoff."""

    __tablename__ = "dead_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    circular_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    error: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
