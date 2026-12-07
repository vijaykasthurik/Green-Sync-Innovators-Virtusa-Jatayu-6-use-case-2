from enum import StrEnum


class SourceKind(StrEnum):
    NATIVE = "native"
    OCR = "ocr"


class PageBucket(StrEnum):
    NATIVE = "NATIVE"
    MIXED = "MIXED"
    OCR = "OCR"
    SCANNED = "SCANNED"


class RelationKind(StrEnum):
    NEW = "new"
    AMENDED = "amended"
    SUPERSEDING = "superseding"
    UNKNOWN = "unknown"


class DocType(StrEnum):
    CIRCULAR = "circular"
    POLICY = "policy"
    RULE_EXPORT = "rule_export"
