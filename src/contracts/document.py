import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.enums import DocType, RelationKind

DatePrecision = Literal["day", "month", "year"]
_DAY_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_ISO_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
_YEAR_ISO_RE = re.compile(r"^\d{4}$")


class DocumentRecord(BaseModel):
    """Document-level intake and processing provenance record."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    doc_type: DocType
    circular_no: str | None = None
    dept_code: str | None = None
    dept_ref: str | None = None
    title: str
    issue_date: date | str | None = None
    issue_date_precision: DatePrecision | None = None
    issue_date_source_text: str | None = None
    effective_date: date | None = None
    source_url: str | None = None
    pdf_sha256: str
    storage_path: str
    relation: RelationKind
    relates_to: list[str]
    page_count: int
    ocr_page_count: int
    is_scanned_doc: bool
    ingested_at: datetime
    failed_page_count: int = 0
    failed_pages: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_issue_date_precision(self) -> "DocumentRecord":
        val = self.issue_date
        if val is None:
            if self.issue_date_precision is not None:
                raise ValueError("issue_date_precision requires issue_date to be set")
            return self
        if isinstance(val, date):
            inferred: DatePrecision = "day"
        elif _DAY_ISO_RE.match(val):
            try:
                self.issue_date = date.fromisoformat(val)
            except ValueError as exc:
                raise ValueError(
                    f"issue_date string must be ISO date, YYYY-MM, or YYYY; got {val!r}"
                ) from exc
            inferred = "day"
        elif _MONTH_ISO_RE.match(val):
            inferred = "month"
        elif _YEAR_ISO_RE.match(val):
            inferred = "year"
        else:
            raise ValueError(f"issue_date string must be ISO date, YYYY-MM, or YYYY; got {val!r}")
        if self.issue_date_precision is None:
            self.issue_date_precision = inferred
        elif self.issue_date_precision != inferred:
            raise ValueError(
                f"issue_date_precision={self.issue_date_precision!r} does not match "
                f"issue_date={val!r} ({inferred!r})"
            )
        return self
