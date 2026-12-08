from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.contracts.enums import DocType
from src.ingestion.models import JobQueueRow


def enqueue(
    session: Session,
    document_id: str,
    pdf_path: str,
    doc_type: DocType,
) -> JobQueueRow:
    """Add a newly validated document to the Layer 2 processing queue."""
    job = JobQueueRow(
        document_id=document_id,
        pdf_path=pdf_path,
        doc_type=doc_type.value,
        status="pending",
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def claim(session: Session) -> JobQueueRow | None:
    """Claim one pending job using SKIP LOCKED semantics where supported."""
    stmt = (
        select(JobQueueRow)
        .where(JobQueueRow.status == "pending")
        .order_by(JobQueueRow.id.asc())
        .limit(1)
    )
    bind = session.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(skip_locked=True)

    job = session.scalar(stmt)
    if job is None:
        return None

    job.status = "claimed"
    job.attempts += 1
    job.claimed_at = datetime.now(UTC)
    session.commit()
    session.refresh(job)
    return job


def mark_done(session: Session, job_id: int) -> None:
    """Mark a claimed queue job as completed."""
    job = session.get(JobQueueRow, job_id)
    if job is not None:
        job.status = "done"
        session.commit()


def mark_failed(
    session: Session,
    job_id: int,
    error: str,
    max_attempts: int = 3,
) -> None:
    """Re-queue or dead-letter a failed job depending on retry count."""
    job = session.get(JobQueueRow, job_id)
    if job is None:
        return
    job.last_error = error
    job.status = "dead_letter" if job.attempts >= max_attempts else "pending"
    session.commit()
