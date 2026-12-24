# Interface contract — Track A ↔ Track B

**Team:** Green Sync Innovators · Virtusa Jatayu Season 6 · Use case 2
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2
**Status:** MERGED & RECONCILED (`integration/track-a-b`). Matches `src/contracts/` programmatically via contract-agreement tests.

---

## Why this file exists

Two people built two halves of one pipeline. This contract governs every boundary object crossing between Track A and Track B.

- **Track A (Susai)** produces the objects below.
- **Track B (Maadu)** consumes them.
- Both sides code against **this contract**, validated by Pydantic v2 (`extra="forbid"`) and AST contract-agreement tests.

---

## The seam

```
Track A                                   Track B
─────────────────────────────────────     ─────────────────────────────────────
Layer 1  Intake
Layer 2  Document intelligence
            │
            ├──► ClauseRegistry  ─────────► Layer 3  A1 / C1 / A2 / C3
            ├──► ContextPack     ─────────► Layer 3  A2 only
            └──► DocumentRecord  ─────────► Layer 6  dashboard provenance + failed-page gate
                                            Layer 4  applicability
                                            Layer 5  gap analysis
                                            Layer 6  report + gate
```

Track A never imports from `src/agents/`.
Track B never imports from `src/ingestion/` or `src/docintel/`, **except** through the
two functions named in "The two call points" below.

---

## Shared package: `src/contracts/`

```
src/contracts/
├── __init__.py
├── fragment.py      TextFragment
├── clause.py        Clause, ClauseRegistry
├── context.py       ContextPack
├── document.py      DocumentRecord
├── settings.py      Settings, settings    (re-exported by config/settings.py)
├── errors.py        PipelineError, DocIntelError, AgentError, CheckFailed
├── obligation.py    Obligation            (Track B writes, Track A never touches)
├── envelope.py      Envelope, Response    (Track B only)
└── enums.py         SourceKind, PageBucket, RelationKind, DocType
```

All contract models enforce `extra="forbid"`.

---

## 1. `TextFragment`

One piece of text pulled off one page. The atom of the whole system.

```python
# src/contracts/fragment.py
from pydantic import BaseModel, ConfigDict, Field
from src.contracts.enums import SourceKind

class TextFragment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    page: int = Field(ge=1)                      # 1-based, as a human counts pages
    bbox: tuple[float, float, float, float]      # x1, y1, x2, y2 in PDF points, origin top-left
    source: SourceKind                           # NATIVE | OCR
    confidence: float = Field(ge=0.0, le=1.0)    # 1.0 for NATIVE, unmodified engine score for OCR
    ocr_engine: str | None = None                # "rapidocr" | "doctr" | "paddle-ppstructure-v3" | None
    block_index: int = Field(ge=0)               # reading order within the page, 0-based
    warnings: tuple[str, ...] = ()               # immutable warning reasons (hashable)
    low_confidence: bool = False                 # True when engine score < 0.85 floor
    lexical_doubt: bool = False                  # separate signal when B1/B2/B3 flagged this unit
    lexical_checks: tuple[str, ...] = ()         # fired lexical check codes ("B1", "B2", "B3")
    groundable: bool = True                      # False if low_confidence, lexical_doubt, or warned
```

Rules Track B relies on:

- `source == NATIVE` ⟹ `confidence == 1.0`, `ocr_engine is None`, `low_confidence == False`, `lexical_doubt == False`.
- `source == OCR` ⟹ `0.0 <= confidence <= 1.0` (unmodified engine score) and `ocr_engine` is non-empty.
- If `low_confidence`, `lexical_doubt`, or `warnings` is non-empty, `groundable` is forced `False`.
- Fragments for one page are returned sorted by `block_index`, which is reading order after layout analysis.
- `bbox` is in PDF points at 72 dpi, origin top-left, y increasing downward.

---

## 2. `Clause`

A legally addressable unit composed of one or more ordered fragments.

```python
# src/contracts/clause.py
class Clause(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    clause_id: str                  # "RBI-2025-26-170::para-9::h"   stable, deterministic
    document_id: str                # "RBI/2025-26/170" or "KVB-MSME-2026-09"
    heading_path: tuple[str, ...]   # ("Part A", "9. Concessions to MSMEs", "(h)")
    text: str                       # the clause as one string, fragments joined
    fragments: tuple[TextFragment, ...]
    char_start: int                 # offset of this clause inside the document's full text
    char_end: int
    page_start: int
    page_end: int
    requires_review: bool = False
    review_reasons: tuple[str, ...] = ()

    @property
    def min_confidence(self) -> float:
        if not self.fragments:
            return 0.0
        return min(f.confidence for f in self.fragments)

    @property
    def has_ocr(self) -> bool:
        return any(f.source == SourceKind.OCR for f in self.fragments)

    @property
    def has_non_groundable(self) -> bool:
        return any(not f.groundable for f in self.fragments)

    @property
    def has_lexical_doubt(self) -> bool:
        return any(f.lexical_doubt or f.low_confidence for f in self.fragments)

    @property
    def needs_human_review(self) -> bool:
        return self.requires_review or self.has_non_groundable or self.has_lexical_doubt
```

---

## 3. `ClauseRegistry`

```python
class ClauseRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    clauses: list[Clause]
    full_text: str                  # the whole document, clause texts joined in order
    def get(self, clause_id: str) -> Clause | None: ...
    def find_quote_spans(self, quote: str) -> list[tuple[str, int, int]]: ...
        # returns [(clause_id, raw_start, raw_end), ...] inside clause.text for EXACT matches
    def find_quote(self, quote: str) -> list[tuple[str, int]]: ...
        # returns [(clause_id, raw_offset_within_clause), ...] across groundable fragments only
```

`find_quote` and `find_quote_spans` are what **C1 quote grounding** calls:

- Exact match only (no fuzzy matching, no stripping of punctuation).
- Normalises only runs of whitespace (collapsed to single spaces) while mapping indices back to raw `clause.text` character offsets.
- `find_quote()` suppresses hits touching any `groundable=False` fragment; `find_quote_spans()` returns raw spans so `C1` can distinguish `fragment_not_groundable` from `quote_not_present_in_source`.

---

## 4. `ContextPack`

What A2, the blind verifier, is allowed to see. **Nothing else reaches it.**

```python
# src/contracts/context.py
class ContextPack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str                      # "CP-<document_id slug>-<nnnn>"
    document_id: str
    target_clauses: list[Clause]      # the clauses under verification
    neighbour_clauses: list[Clause]   # one before, one after, for context
    defined_terms: dict[str, str]     # term -> definition, pulled from the document
    document_meta: dict[str, str]     # circular_no, dept_code, issue_date, subject
    requires_review: bool = False     # True if any target clause requires review / has non-groundable fragments
    review_reasons: list[str] = Field(default_factory=list)
```

It must **not** contain anything A1 produced, any draft/verified obligation, or hint fields. Track B's Context Broker enforces this at the boundary.

---

## 5. `DocumentRecord`

```python
# src/contracts/document.py
DatePrecision = Literal["day", "month", "year"]

class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    doc_type: DocType                 # CIRCULAR | POLICY | RULE_EXPORT
    circular_no: str | None = None    # "RBI/2025-26/170"
    dept_code: str | None = None
    dept_ref: str | None = None
    title: str
    issue_date: date | str | None = None  # date for day precision; "YYYY-MM" or "YYYY" if partial
    issue_date_precision: DatePrecision | None = None
    issue_date_source_text: str | None = None
    effective_date: date | None = None
    source_url: str | None = None
    pdf_sha256: str
    storage_path: str                 # MinIO key or local path
    relation: RelationKind            # NEW | AMENDED | SUPERSEDING | UNKNOWN
    relates_to: list[str]             # document_ids this amends or supersedes
    page_count: int
    ocr_page_count: int
    is_scanned_doc: bool              # ocr_page_count / page_count > 0.80
    ingested_at: datetime
    failed_page_count: int = 0
    failed_pages: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
```

`is_scanned_doc == True` prevents auto-pass; any clause intersecting `failed_pages` must not produce a `ChangeIntent`.

---

## 6. Enums (`src/contracts/enums.py`)

```python
# src/contracts/enums.py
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
```

---

## 7. `Settings` (`src/contracts/settings.py`)

```python
# src/contracts/settings.py
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_a_base_url: str = "https://service-a.example/v1"
    service_a_api_key_1: str = ""
    service_a_api_key_2: str = ""
    service_a_api_key_3: str = ""
    service_a_api_key_4: str = ""

    service_b_api_key: str = ""
    service_b_base_url: str = "https://service-b.example/v1"
    local_service_base_url: str = "http://localhost:11434/v1"

    database_url: str = "sqlite:///storage/pipeline.db"
    storage_dir: Path = Path("./storage")

    llm_cache: bool = True
    llm_cache_dir: Path = Path("./storage/llm_cache")
    ocr_cache_dir: Path = Path("./storage/ocr_cache")

    log_level: str = "INFO"
```

---

## The two call points

Track B calls exactly these two functions and nothing else from Track A:

```python
# src/docintel/api.py        <- Track A owns this file, Track B imports from it

def process_document(pdf_path: str, doc_type: DocType) -> tuple[DocumentRecord, ClauseRegistry]:
    """Run the full Layer 2 pipeline on one PDF. Deterministic: the same file in,
    the same clause_ids out. Raises DocIntelError on an unusable file."""

def build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack:
    """Assemble the pack for A2. Pure function over the registry, no I/O."""
```

---

## Error type

```python
# src/contracts/errors.py
class PipelineError(Exception):
    """base"""
class DocIntelError(PipelineError):
    """Track A: the document cannot be processed. Carries .stage and .detail."""
class AgentError(PipelineError):
    """Track B: an agent call failed. Carries .agent, .retry_index, .detail."""
class CheckFailed(PipelineError):
    """Track B: a code check rejected the output. Carries .check, .reason."""
```


---

## 8. Rule Lifecycle Contracts (`src/contracts/rule.py`)

```python
# src/contracts/rule.py
class RuleStatus(StrEnum):
    DRAFT = "draft"
    SHADOW = "shadow"
    LIVE = "live"
    RETIRED = "retired"


class RuleVersion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int = 1
    status: RuleStatus = RuleStatus.DRAFT
    description: str = ""
    dsl: str = ""
    action: str | None = None
    subject: str | None = None
    document_id: str | None = None
    keywords: list[str] = Field(default_factory=list)
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    linked_policy_clause: str | None = None
    effective_date: date | None = None
    last_changed: date | None = None

    parent_version: int | None = None
    share: int | None = Field(default=None, ge=0, le=100)
    change_intent: str | None = None
    obligation: str | None = None
    source_circular: str | None = None
    source_quote: str | None = None
    created_at: str
    created_by: str


class Decision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Normalised effect name from THEN clause; reserved: "no_match", "indeterminate"
    outcome: str
    rule_id: str
    rule_version: int
    matched: bool
    reason: str


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    validator: str
    passed: bool | None
    reason: str
```
