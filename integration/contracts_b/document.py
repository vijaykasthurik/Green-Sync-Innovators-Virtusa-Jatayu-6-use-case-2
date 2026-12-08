from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from src.contracts.enums import DocType, RelationKind


class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    doc_type: DocType  # CIRCULAR | POLICY | RULE_EXPORT
    circular_no: str | None = None  # "RBI/2025-26/170"
    dept_code: str | None = None
    title: str
    issue_date: date | None = None
    effective_date: date | None = None
    source_url: str | None = None
    pdf_sha256: str
    storage_path: str  # MinIO key or local path
    relation: RelationKind  # NEW | AMENDED | SUPERSEDING | UNKNOWN
    relates_to: list[str]  # document_ids this amends or supersedes
    page_count: int
    ocr_page_count: int
    is_scanned_doc: bool  # ocr_page_count / page_count > 0.80
    ingested_at: datetime
