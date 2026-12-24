# Stage 0 — Contract & Dependency Diff (`Track A` vs `Track B`)

- **Track A source path:** `D:\Virtusa\Jatayu_UC2_Susai (2)\Jatayu_UC2_Susai (2)` (outer wrapper: `D:\Virtusa\Jatayu_UC2_Susai (2)`, branch: `track-a/final`, HEAD: `29868ab`)
- **Track B base path:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2` (base branch `track-b/fix-round-3` @ `dce9183`, integration branch `integration/track-a-b`)
- **Snapshot files:**
  - `integration/contracts_a/{enums,fragment,clause,document,context}.py`
  - `integration/contracts_b/{enums,fragment,clause,document,context}.py`
  - `integration/interface_contract_a.md`, `integration/interface_contract_b.md`
  - `integration/pyproject_a.toml`, `integration/pyproject_b.toml`

---

## 1. Overlapping Files & Field Comparison Table

### A. `enums.py`
| Symbol | Track A (`contracts_a/enums.py`) | Track B (`contracts_b/enums.py`) | Difference |
|---|---|---|---|
| `SourceKind` | `NATIVE = "native"`, `OCR = "ocr"` | `NATIVE = "native"`, `OCR = "ocr"` | Docstring only; identical values |
| `PageBucket` | `TEXT_ONLY = "text_only"`, `HYBRID = "hybrid"`, `OCR_NEEDED = "ocr_needed"`, `EMPTY = "empty"` | `NATIVE = "NATIVE"`, `MIXED = "MIXED"`, `OCR = "OCR"`, `SCANNED = "SCANNED"` | **Different enum members & values** (Track A uses it across router/api/tests; Track B does not reference it) |
| `RelationKind` | `NEW = "new"`, `AMENDED = "amended"`, `SUPERSEDING = "superseding"`, `UNKNOWN = "unknown"` | Identical values | Docstring only |
| `DocType` | `CIRCULAR = "circular"`, `POLICY = "policy"`, `RULE_EXPORT = "rule_export"` | Identical values | Docstring only |

```diff
--- contracts_b/enums.py
+++ contracts_a/enums.py
@@ -2,18 +2,24 @@
 
 
 class SourceKind(StrEnum):
+    """Origin of an extracted text fragment."""
+
     NATIVE = "native"
     OCR = "ocr"
 
 
 class PageBucket(StrEnum):
-    NATIVE = "NATIVE"
-    MIXED = "MIXED"
-    OCR = "OCR"
-    SCANNED = "SCANNED"
+    """Routing decision bucket for a PDF page."""
+
+    TEXT_ONLY = "text_only"
+    HYBRID = "hybrid"
+    OCR_NEEDED = "ocr_needed"
+    EMPTY = "empty"
```

### B. `fragment.py` (`TextFragment`)
| Field / Validator | Track A | Track B | Difference |
|---|---|---|---|
| `model_config` | `ConfigDict(frozen=True)` | `ConfigDict(extra="forbid")` | **Conflict:** A freezes for hashability without `extra="forbid"`; B sets `extra="forbid"` without `frozen=True` |
| `text`, `page`, `bbox`, `source`, `confidence`, `ocr_engine` | Identical types & defaults | Identical types & defaults | Same |
| `block_index` | `int = Field(ge=0)` | `int` (no `ge=0`) | A adds lower bound `ge=0` |
| `warnings` | `tuple[str, ...] = ()` | *Absent* | Present in Track A only |
| `low_confidence` | `bool = False` | `bool = False` | Identical |
| `lexical_doubt` | `bool = False` | `bool = False` | Identical |
| `lexical_checks` | `tuple[str, ...] = ()` | *Absent* | Present in Track A only |
| `groundable` | `bool = True` | `bool = True` | Identical |
| Validator | `_consistent`: native rejects `low_confidence`/`lexical_doubt`, auto-sets `groundable=False` when warned/doubted | `_validate_source_invariants`: rejects `confidence >= 1.0` for `OCR` and empty/whitespace `ocr_engine` | Complementary invariants (note: B strictly checks `OCR.confidence < 1.0` & `ocr_engine.strip()`, A auto-sets `groundable=False`) |

```diff
--- contracts_b/fragment.py
+++ contracts_a/fragment.py
@@ -4,35 +4,38 @@
 
 class TextFragment(BaseModel):
-    model_config = ConfigDict(extra="forbid")
+    """One piece of extracted text on a single page with bounding-box provenance."""
+
+    model_config = ConfigDict(frozen=True)
 
     text: str
     page: int = Field(ge=1)
     bbox: tuple[float, float, float, float]
     source: SourceKind
     confidence: float = Field(ge=0.0, le=1.0)
     ocr_engine: str | None = None
-    block_index: int
-    groundable: bool = True
+    block_index: int = Field(ge=0)
+    warnings: tuple[str, ...] = ()
     low_confidence: bool = False
     lexical_doubt: bool = False
+    lexical_checks: tuple[str, ...] = ()
+    groundable: bool = True
```

### C. `clause.py` (`Clause` and `ClauseRegistry`)
| Field / Method | Track A | Track B | Difference |
|---|---|---|---|
| `Clause.model_config` | `ConfigDict(frozen=True)` | `ConfigDict(extra="forbid")` | **Conflict:** `frozen=True` (A) vs `extra="forbid"` (B) |
| `Clause.heading_path` | `tuple[str, ...]` | `list[str]` | Container type (`tuple` vs `list`; Pydantic coerces JSON arrays/lists to tuple) |
| `Clause.fragments` | `tuple[TextFragment, ...]` | `list[TextFragment]` | Container type (`tuple` vs `list`; Pydantic coerces lists to tuple) |
| `Clause.requires_review` | `bool = False` | `bool = False` | Identical |
| `Clause.review_reasons` | `tuple[str, ...] = ()` | *Absent* | Present in Track A only |
| `Clause._sync_review_flags` | Present (auto-sets `requires_review` & `review_reasons`) | *Absent* | Present in Track A only |
| `Clause.min_confidence` | `min(f.confidence for f in self.fragments)` (no empty guard) | Returns `0.0` if `not self.fragments` | B has empty-fragment guard |
| `Clause.has_non_groundable`, `has_lexical_doubt`, `needs_human_review` | *Absent* | Present (`@property` helpers) | Present in Track B only |
| `ClauseRegistry.model_config` | None (default) | `ConfigDict(extra="forbid")` | B sets `extra="forbid"` |
| `ClauseRegistry.find_quote` | Returns `[(clause_id, idx_map[pos])]` (raw offset), skips hits overlapping `groundable=False` fragments | Returns `[(clause_id, raw_start)]` across all fragments, plus `find_quote_spans()` | Both return raw offsets; A skips `not frag.groundable` |

```diff
--- contracts_b/clause.py
+++ contracts_a/clause.py
@@ -37,2 +45,3 @@
-    model_config = ConfigDict(extra="forbid")
+    model_config = ConfigDict(frozen=True)
...
-    heading_path: list[str]
-    fragments: list[TextFragment]
+    heading_path: tuple[str, ...]
+    fragments: tuple[TextFragment, ...]
+    requires_review: bool = False
+    review_reasons: tuple[str, ...] = ()
```

### D. `document.py` (`DocumentRecord`)
| Field / Validator | Track A | Track B | Difference |
|---|---|---|---|
| `model_config` | None (default) | `ConfigDict(extra="forbid")` | B sets `extra="forbid"` |
| `circular_no`, `dept_code`, `effective_date`, `source_url` | No defaults (`str \| None`, `date \| None`) | Default `None` | A requires explicit passing (nullable), B defaults `None` |
| `dept_ref` | `str \| None = None` | *Absent* | Present in Track A only |
| `issue_date` | `date \| str \| None` (no default; `"YYYY-MM"`/`"YYYY"` allowed) | `date \| None = None` | Widened type (`date \| str \| None`) + no default in A |
| `issue_date_precision` | `DatePrecision \| None = None` (`Literal["day", "month", "year"]`) | *Absent* | Present in Track A only |
| `issue_date_source_text` | `str \| None = None` | *Absent* | Present in Track A only |
| `failed_page_count` | `int = 0` | *Absent* | Present in Track A only |
| `failed_pages` | `list[int] = Field(default_factory=list)` | *Absent* | Present in Track A only |
| `warnings` | `list[str] = Field(default_factory=list)` | *Absent* | Present in Track A only |
| `_sync_issue_date_precision` | Validates/syncs `issue_date_precision` | *Absent* | Present in Track A only |

### E. `context.py` (`ContextPack`) — Also Edited in Both
| Field / Validator | Track A | Track B | Difference |
|---|---|---|---|
| `model_config` | None (default) | `ConfigDict(extra="forbid")` | B sets `extra="forbid"` |
| `requires_review` | `bool = False` | *Absent* | Present in Track A only |
| `review_reasons` | `list[str] = Field(default_factory=list)` | *Absent* | Present in Track A only |
| `_sync_review_flags` | Auto-propagates from `target_clauses` | *Absent* | Present in Track A only |

### F. Other `src/contracts/` Files
- **Track A only:** `settings.py` (identical fields to Track B's `config/settings.py`), `__init__.py` (exports all contract symbols + `settings`).
- **Track B only:** `obligation.py`, `envelope.py`.
- **Both (Minor docstring only):** `errors.py` (identical exception signatures/attributes).

---

## 2. `docs/INTERFACE_CONTRACT.md` Comparison
- **Track A (`interface_contract_a.md`, 390 lines):** Synced with Track A's Round 2/3 & Final contract fields (`warnings`, `low_confidence`, `lexical_doubt`, `lexical_checks`, `groundable`, `requires_review`, `review_reasons` on `Clause` & `ContextPack`, `dept_ref`, `DatePrecision`, `failed_page_count`, `failed_pages`, `Settings`, `errors.py`, lowercase `PageBucket` values, and `"doctr"` in `ocr_engine`). Note it did not list Track B's `extra="forbid"` or `Clause.needs_human_review`/`ClauseRegistry.find_quote_spans`.
- **Track B (`interface_contract_b.md`, 300 lines):** Older frozen baseline (`TextFragment` 7 fields, `Clause` without `requires_review`/`review_reasons`, `ContextPack` without `requires_review`/`review_reasons`, `DocumentRecord` without `dept_ref`/partial `issue_date`/`failed_pages`/`warnings`, omits `settings.py` section and `PageBucket` enum block).

---

## 3. Dependency Comparison (`pyproject_a.toml` vs `pyproject_b.toml`)
- **Identical base dependencies:** `pydantic>=2.6`, `pydantic-settings>=2.2`, `sqlalchemy>=2.0`, `python-dotenv>=1.0`, `httpx>=0.27`, `tenacity>=8.2`, `pymupdf>=1.24`, `feedparser>=6.0`, `beautifulsoup4>=4.12`, `lxml>=5.0`, `numpy>=1.26`, `opencv-python-headless>=4.9`, `rapidocr-onnxruntime>=1.3`, `chat-api>=1.30`, `streamlit>=1.35`, `sentence-transformers>=3.0`.
- **`[project.optional-dependencies]`:**
  - Track A `ocr`: `["python-doctr>=1.0", "paddlepaddle>=2.6", "paddleocr>=2.8"]` (`python-doctr>=1.0` added).
  - Track B `ocr`: `["paddlepaddle>=2.6", "paddleocr>=2.8"]` (Paddle excluded from active runtime due to `protobuf<=3.20.2` vs `streamlit 1.68.0` / `onnxruntime 1.32.0` `protobuf==7.36.2` + `numpy==2.4.6`).
- **Build & pytest config differences:**
  - `pyproject_b.toml` includes `"config*"` in `[tool.setuptools.packages.find]`, adds `asyncio_default_fixture_loop_scope = "function"`, and `markers = ["live_local: tests requiring a local Local service server with embedding-model-a"]`.
- **Observed Track B `.venv` key installed packages:** `pymupdf==2.2` (`pymupdf_layout==2.2`, `pymupdf4llm==2.2`), `rapidocr-onnxruntime==1.4.4`, `torch==2.15.0`, `chat-api==3.65.0`, `streamlit==1.68.0`, `onnxruntime==1.32.0`, `numpy==2.4.6`, `protobuf==7.36.2`, `pydantic==2.14.4`. (`python-doctr` is not yet installed in Track B `.venv`; Track A `.venv` uses `uv` trampoline pointing to Susai's Python path).
