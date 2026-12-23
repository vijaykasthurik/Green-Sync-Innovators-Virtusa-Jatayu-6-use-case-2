"""Negative confirmation — distinguishes confirmed absence from unconfirmed or unsearched.

When the system reports that a policy corpus does not cover an obligation, it MUST
return exactly one of three explicit verdicts:
  - ``absent_confirmed``: corpus covers this subject area AND the obligation is not in it
  - ``absent_unconfirmed``: not found, but the corpus does not cover this subject area
  - ``not_searched``: search could not run at all (no policy, no index, or no embedder)
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ConfirmationVerdict = Literal[
    "absent_confirmed",
    "absent_unconfirmed",
    "not_searched",
]

VERDICT_LABELS: dict[ConfirmationVerdict, str] = {
    "absent_confirmed": "Not covered (confirmed against indexed subject area)",
    "absent_unconfirmed": "Not found (unconfirmed — subject area not covered by corpus)",
    "not_searched": "Not searched (policy, index, or embedder unavailable)",
}


class CorpusDocumentEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: str
    path: str
    sha256: str
    page_count: int
    ingested_at: str
    subject_areas: list[str] = Field(default_factory=list)


class CorpusManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = "1.0"
    documents: list[CorpusDocumentEntry] = Field(default_factory=list)

    def covered_subject_areas(self) -> set[str]:
        return {
            area.strip().lower()
            for doc in self.documents
            for area in doc.subject_areas
            if area.strip()
        }


class NegativeConfirmationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: ConfirmationVerdict
    label: str
    subject_area: str
    reason: str
    covered_by_documents: list[str] = Field(default_factory=list)


def load_manifest(path: str | Path) -> CorpusManifest:
    """Load and validate ``data/corpus/manifest.json``."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return CorpusManifest.model_validate(raw)


def _extract_subject_area(obligation: Any) -> str:
    if isinstance(obligation, dict):
        return str(obligation.get("subject_area") or obligation.get("subject") or "").strip()
    return str(
        getattr(obligation, "subject_area", None) or getattr(obligation, "subject", "") or ""
    ).strip()


def _subject_tokens(subject: str) -> set[str]:
    return {t for t in subject.lower().replace("-", " ").split() if len(t) >= 3}


def _matching_docs(subject: str, documents: Iterable[CorpusDocumentEntry]) -> list[str]:
    subj_norm = subject.strip().lower()
    if not subj_norm:
        return []
    subj_toks = _subject_tokens(subj_norm)
    matched: list[str] = []
    for doc in documents:
        areas = [a.strip().lower() for a in doc.subject_areas if a.strip()]
        if any(a == subj_norm or a in subj_norm or subj_norm in a for a in areas):
            matched.append(doc.doc_id)
            continue
        area_toks = {tok for a in areas for tok in _subject_tokens(a)}
        if subj_toks and (subj_toks & area_toks):
            matched.append(doc.doc_id)
    return matched


def negative_confirmation(
    obligation: Any,
    corpus: CorpusManifest | None,
    *,
    search_ran: bool = True,
    index_available: bool = True,
    embedder_available: bool = True,
    found: bool = False,
) -> NegativeConfirmationResult:
    """Return one of three verdicts for an obligation not matched in the policy corpus.

    Never collapses ``absent_unconfirmed`` or ``not_searched`` into ``absent_confirmed``.
    """
    subject = _extract_subject_area(obligation)

    if corpus is None or not corpus.documents:
        return NegativeConfirmationResult(
            verdict="not_searched",
            label=VERDICT_LABELS["not_searched"],
            subject_area=subject,
            reason="no policy corpus loaded",
        )

    if not search_ran or not index_available or not embedder_available:
        missing: list[str] = []
        if not index_available:
            missing.append("index")
        if not embedder_available:
            missing.append("embedder")
        if not search_ran and not missing:
            missing.append("search")
        return NegativeConfirmationResult(
            verdict="not_searched",
            label=VERDICT_LABELS["not_searched"],
            subject_area=subject,
            reason=f"search could not run: {', '.join(missing)} unavailable",
        )

    if found:
        raise ValueError("negative_confirmation is only for obligations not found in the corpus")

    covering_docs = _matching_docs(subject, corpus.documents)
    if covering_docs:
        return NegativeConfirmationResult(
            verdict="absent_confirmed",
            label=VERDICT_LABELS["absent_confirmed"],
            subject_area=subject,
            reason=f"subject area covered by {', '.join(covering_docs)}; obligation not present",
            covered_by_documents=covering_docs,
        )

    return NegativeConfirmationResult(
        verdict="absent_unconfirmed",
        label=VERDICT_LABELS["absent_unconfirmed"],
        subject_area=subject,
        reason="corpus manifest does not cover this subject area; absence is unconfirmed",
    )
