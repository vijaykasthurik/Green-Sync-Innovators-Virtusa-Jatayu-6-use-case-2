from enum import StrEnum


class SourceKind(StrEnum):
    """Origin of an extracted text fragment."""

    NATIVE = "native"
    OCR = "ocr"


class PageBucket(StrEnum):
    """Routing decision bucket for a PDF page."""

    TEXT_ONLY = "text_only"
    HYBRID = "hybrid"
    OCR_NEEDED = "ocr_needed"
    EMPTY = "empty"


class RelationKind(StrEnum):
    """Relationship of an incoming circular to prior known documents."""

    NEW = "new"
    AMENDED = "amended"
    SUPERSEDING = "superseding"
    UNKNOWN = "unknown"


class DocType(StrEnum):
    """High-level document classification across the pipeline."""

    CIRCULAR = "circular"
    POLICY = "policy"
    RULE_EXPORT = "rule_export"
