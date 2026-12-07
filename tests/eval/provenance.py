"""Gold-set provenance manifest and auditable human-verification workflow (Track B B10)."""

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from src.contracts.obligation import Obligation, ThresholdSpec

GOLD_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "gold"
DEFAULT_MANIFEST_PATH = GOLD_DIR / "real_provenance_manifest.json"
DEFAULT_HISTORY_PATH = GOLD_DIR / "verification_history.jsonl"


class RealGoldRecord(BaseModel):
    """A genuine regulatory gold-set candidate or human-verified obligation with provenance."""

    obligation_id: str
    document_id: str
    document_title: str
    source_url: str
    source_file: str
    source_sha256: str
    page_or_section: str
    clause_id: str
    quote: str
    subject: str
    action: Literal["require", "prohibit", "permit", "report", "disclose"]
    condition: str | None = None
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_date: date | None = None
    review_status: Literal["pending", "approved", "rejected"] = "pending"
    reviewer: str | None = None
    verified_at_utc: datetime | None = None
    reviewer_notes: str | None = None

    def to_obligation(self) -> Obligation:
        if self.review_status != "approved" or not self.reviewer:
            raise ValueError(
                f"Record {self.obligation_id} is '{self.review_status}', not human-approved."
            )
        return self.to_reference_obligation(verified_by="human")

    def to_reference_obligation(
        self, *, verified_by: Literal["maker_checker", "human"] = "maker_checker"
    ) -> Obligation:
        return Obligation(
            obligation_id=self.obligation_id,
            version=1,
            document_id=self.document_id,
            clause_id=self.clause_id,
            quote=self.quote,
            subject=self.subject,
            action=self.action,
            condition=self.condition,
            threshold=self.threshold,
            exceptions=self.exceptions,
            effective_date=self.effective_date,
            has_ocr=False,
            min_confidence=1.0,
            is_scanned_doc=False,
            verified_by=verified_by,
        )


class VerificationHistoryEvent(BaseModel):
    """Immutable audit record of a human verification decision on a gold-set record."""

    event_id: str
    obligation_id: str
    previous_status: Literal["pending", "approved", "rejected"]
    new_status: Literal["pending", "approved", "rejected"]
    reviewer: str
    timestamp_utc: datetime
    source_sha256: str
    notes: str = ""


class GoldProvenanceManifest(BaseModel):
    """Container for genuine regulatory gold-set records and their source documents."""

    dataset_name: str
    created_at_utc: datetime
    sources: list[dict[str, str]]
    records: list[RealGoldRecord]


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_provenance_manifest(path: Path | None = None) -> GoldProvenanceManifest:
    target = path or DEFAULT_MANIFEST_PATH
    return GoldProvenanceManifest.model_validate_json(target.read_text(encoding="utf-8"))


def save_provenance_manifest(manifest: GoldProvenanceManifest, path: Path | None = None) -> None:
    target = path or DEFAULT_MANIFEST_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")


def record_human_review(
    *,
    obligation_id: str,
    decision: Literal["approved", "rejected"],
    reviewer: str,
    notes: str = "",
    manifest_path: Path | None = None,
    history_path: Path | None = None,
    sources_root: Path | None = None,
) -> RealGoldRecord:
    """Apply an explicit human review decision with SHA-256 verification and audit history."""
    clean_reviewer = reviewer.strip()
    if not clean_reviewer:
        raise ValueError("Reviewer identity must be non-empty.")

    m_path = manifest_path or DEFAULT_MANIFEST_PATH
    h_path = history_path or DEFAULT_HISTORY_PATH
    root = sources_root or m_path.parent

    manifest = load_provenance_manifest(m_path)
    target_rec: RealGoldRecord | None = None
    for rec in manifest.records:
        if rec.obligation_id == obligation_id:
            target_rec = rec
            break
    if target_rec is None:
        raise KeyError(f"Unknown obligation_id: {obligation_id}")

    src_path = root / target_rec.source_file
    if not src_path.exists():
        raise FileNotFoundError(f"Source document missing: {src_path}")
    actual_sha = compute_file_sha256(src_path)
    if actual_sha != target_rec.source_sha256:
        raise ValueError(
            f"Source SHA-256 mismatch for {target_rec.source_file}: "
            f"expected {target_rec.source_sha256}, got {actual_sha}"
        )

    now = datetime.now(UTC)
    prev_status = target_rec.review_status
    target_rec.review_status = decision
    target_rec.reviewer = clean_reviewer
    target_rec.verified_at_utc = now
    target_rec.reviewer_notes = notes.strip() or None

    save_provenance_manifest(manifest, m_path)

    ev = VerificationHistoryEvent(
        event_id=f"ver-{uuid4().hex[:10]}",
        obligation_id=obligation_id,
        previous_status=prev_status,
        new_status=decision,
        reviewer=clean_reviewer,
        timestamp_utc=now,
        source_sha256=actual_sha,
        notes=notes.strip(),
    )
    h_path.parent.mkdir(parents=True, exist_ok=True)
    with h_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev.model_dump(mode="json")) + "\n")

    return target_rec


def approved_obligations_from_manifest(manifest: GoldProvenanceManifest) -> list[Obligation]:
    """Return only obligations that have been explicitly approved by a named human reviewer."""
    return [
        r.to_obligation() for r in manifest.records if r.review_status == "approved" and r.reviewer
    ]
