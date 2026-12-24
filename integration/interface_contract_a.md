# Interface contract — Track A ↔ Track B

**Team:** Green Sync Innovators · Virtusa Jatayu Season 6 · Use case 2
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2
**Status:** PROPOSED SYNC MATCHING `src/contracts/` (pending Susai and Maadu review/approval in one pass; full field delta in `docs/track-a-contract-delta.md`). Changing anything in this file needs a PR that both Susai and Maadu approve.

---

## Why this file exists

Two people are building two halves of one pipeline. They will not finish at the same time.
This file is the only thing that lets them work without waiting for each other.

- **Track A (Susai)** produces the objects below.
- **Track B (Maadu)** consumes them.
- Both sides code against **this file**, not against each other's code.
- Both sides use the **same fixture files** (`tests/fixtures/`) so neither is blocked.

If you need something that is not in this file, do not invent it in your own code.
Open an issue, agree, change this file in a PR, then both sides update.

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
            └──► DocumentRecord  ─────────► Layer 6  dashboard provenance
                                            Layer 4  applicability
                                            Layer 5  gap analysis
                                            Layer 6  report + gate
```

Track A never imports from `src/agents/`.
Track B never imports from `src/ingestion/` or `src/docintel/`, **except** through the
two functions named in "The two call points" below.

---

## Shared package: `src/contracts/`

Owned by nobody. Both tracks import from it. Changed only by agreed PR.

```
src/contracts/
├── __init__.py
├── fragment.py      TextFragment
├── clause.py        Clause, ClauseRegistry
├── context.py       ContextPack
├── document.py      DocumentRecord
├── settings.py      Settings, settings
├── errors.py        PipelineError, DocIntelError, AgentError, CheckFailed
├── obligation.py    Obligation            (Track B writes, Track A never touches)
├── envelope.py      Envelope, Response    (Track B only, lives here for visibility)
└── enums.py         SourceKind, PageBucket, RelationKind, DocType
```

All of them are **pydantic v2 `BaseModel`** classes. Not dicts, not dataclasses.
Reason: validation happens at the boundary, automatically, and both sides get the same
error when a field is wrong.

---

## 1. `TextFragment`

One piece of text pulled off one page. The atom of the whole system.

```python
# src/contracts/fragment.py
from pydantic import BaseModel, ConfigDict, Field
from src.contracts.enums import SourceKind

class TextFragment(BaseModel):
    model_config = ConfigDict(frozen=True)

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

- `source == NATIVE` ⟹ `confidence == 1.0` and `ocr_engine is None`.
- `source == OCR` ⟹ `confidence < 1.0` and `ocr_engine` is set.
- Fragments for one page are returned sorted by `block_index`, which is reading order
  after layout analysis — **not** raw PDF object order.
- `bbox` is in PDF points at 72 dpi, origin top-left, y increasing downward.
  This is PyMuPDF's convention. Do not switch to bottom-left origin.

---

## 2. `Clause`

A legally addressable unit. One or more fragments.

```python
# src/contracts/clause.py
class Clause(BaseModel):
    model_config = ConfigDict(frozen=True)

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
        return min(f.confidence for f in self.fragments)

    @property
    def has_ocr(self) -> bool:
        return any(f.source == SourceKind.OCR for f in self.fragments)
```

`clause_id` must be **deterministic**: the same PDF processed twice gives the same ids.
Do not use UUIDs, counters, or anything time-based. Track B stores these ids inside
obligations, and they have to survive a reprocess.

Format: `{document_id with / and . replaced by -}::{heading slug}::{sub-label}`

---

## 3. `ClauseRegistry`

```python
class ClauseRegistry(BaseModel):
    document_id: str
    clauses: list[Clause]
    full_text: str                  # the whole document, clause texts joined in order
    def get(self, clause_id: str) -> Clause | None: ...
    def find_quote(self, quote: str) -> list[tuple[str, int]]: ...
        # returns [(clause_id, char_offset_within_clause), ...] for EXACT matches only
```

`find_quote` is what **C1 quote grounding** calls. It is Track A's code and Track B's
most important dependency.

- Exact match only. No fuzzy matching. No stripping of punctuation.
- Normalise **only** this, before comparing, on both the quote and the text:
  collapse runs of whitespace (including newlines) to one space, and strip leading and
  trailing whitespace. Nothing else.
- Returns an empty list when the quote is not present. That empty list is what makes
  C1 reject a hallucinated obligation, so it must never return a near miss.

---

## 4. `ContextPack`

What A2, the blind verifier, is allowed to see. **Nothing else reaches it.**

```python
# src/contracts/context.py
class ContextPack(BaseModel):
    pack_id: str                      # "CP-<document_id slug>-<nnnn>"
    document_id: str
    target_clauses: list[Clause]      # the clauses under verification
    neighbour_clauses: list[Clause]   # one before, one after, for context
    defined_terms: dict[str, str]     # term -> definition, pulled from the document
    document_meta: dict[str, str]     # circular_no, dept_code, issue_date, subject
    requires_review: bool = False     # True if any target clause requires review / has non-groundable fragments
    review_reasons: list[str] = Field(default_factory=list)
```

It must **not** contain, now or ever:

- anything A1 produced
- any obligation, draft or verified
- any field named `hint`, `suggestion`, `expected`, or similar

Track B's Context Broker enforces this at the boundary too, but Track A must not put it
there in the first place.

---

## 5. `DocumentRecord`

```python
# src/contracts/document.py
DatePrecision = Literal["day", "month", "year"]

class DocumentRecord(BaseModel):
    document_id: str
    doc_type: DocType                 # CIRCULAR | POLICY | RULE_EXPORT
    circular_no: str | None           # "RBI/2025-26/170"
    dept_code: str | None
    dept_ref: str | None = None
    title: str
    issue_date: date | str | None     # date for day precision; "YYYY-MM" or "YYYY" if partial
    issue_date_precision: DatePrecision | None = None
    issue_date_source_text: str | None = None
    effective_date: date | None
    source_url: str | None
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

`is_scanned_doc == True` is a **risk signal** Track B must honour: an obligation whose
clauses come from such a document can never auto-pass Phase 4. See
`PROMPT_Maadu.md`, step B7.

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

Nothing else. If Track B needs a third function, that is a PR against this file.

---

## Fixtures: how neither side waits

`tests/fixtures/` is committed to the repo. **Track A fills it; Track B codes against it
from day one.**

```
tests/fixtures/
├── pdfs/
│   ├── kvb_msme_policy.pdf          25 pages, page 25 is an image table
│   ├── rbi_prepayment_charges.pdf   short, born-digital
│   └── scanned_sample.pdf           fully scanned, for the SCANNED_DOC path
├── registries/
│   ├── kvb_msme_policy.registry.json        ClauseRegistry.model_dump_json()
│   └── rbi_prepayment_charges.registry.json
├── packs/
│   └── CP-rbi-prepayment-0001.json          ContextPack.model_dump_json()
└── gold/
    └── obligations.jsonl                     human-verified, Track B owns this
```

**Milestone M2: Track A commits at least one real `registries/*.json`. Nothing else in
Track A matters more, because Track B is reading a hand-written stand-in until it lands.**
Once it does, Track B switches to the real file and any mismatch is a bug in the contract,
found early — which is the point.

A tiny loader both sides use:

```python
# tests/fixtures/__init__.py
def load_registry(name: str) -> ClauseRegistry: ...
def load_pack(name: str) -> ContextPack: ...
```

---

## Error type

One shared exception base, so the orchestrator can tell a document problem from an agent
problem.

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

## Integration checkpoints

Do not leave integration to the last day. Three fixed points:

Work to milestones, not to dates. A milestone is done when the stated thing demonstrably
works, and each one is a PR into `main` that both people review.

| | What must be true |
|---|---|
| **M1 · Contracts** | `src/contracts/` merged. Both tracks import from it. Track B is blocked until this lands. |
| **M2 · First registry** | Track A commits one real registry JSON. Track B loads it and runs A1 against it instead of the stand-in. |
| **M3 · Real grounding** | `process_document()` runs end to end on the KVB PDF, and Track B's C1 grounds a real quote against the real registry. |
| **M4 · Joint run** | PDF in one end, Change Intent out the other, both tracks in one process. |

M1 before anything. M2 as early as Track A can manage — every hour it is late, Track B is
coding against a guess. M3 is where the contract stops being theory. M4 is the demo.

Do not leave integration until the end. `PROMPT_INTEGRATION.md` is the step-by-step for
M3 and M4, and it is written to be run as soon as both halves exist, not once.
