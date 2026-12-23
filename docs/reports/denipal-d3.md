# Milestone D3 Report — Reference Closure

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (`src/knowledge/closure.py` built beside Akash S M's files; `artifact.json` key request filed in `docs/contracts/ARTIFACT_REQUESTS.md`)

## What Was Built

- `src/knowledge/closure.py`:
  - Extends outward from `src/ingestion/relation.py` (reuses `relation.resolve`, `_CIRCULAR_ANY_RE`, `_DEPT_REF_RE`, `_NAMED_DIRECTION_RE`, and `_normalise_title` without modifying `relation.py`).
  - Walks circular numbers, department references, named Master Directions/Directions, paragraph/clause pointers (`as per paragraph 4.2 of the Master Direction dated...`), and annexure/appendix pointers.
  - Classifies each reference as `present`, `absent`, or `unresolvable`.
  - Produces `ClosureReport` with `corpus_complete: bool`, `unresolved`, and `missing_names`.
  - Provides `annotate_comparison_closure(comparison, report)` to attach `corpus_complete` and `missing_references` onto comparison payloads.
- `docs/contracts/ARTIFACT_REQUESTS.md`: Requests `corpus_complete` and `missing_references` keys on `artifact.json` without editing `artifact.json` directly.
- `tests/test_knowledge/test_closure.py`: Tests complete corpus, missing circular/annexure/paragraph pointers, vague unresolvable annexure pointers, and comparison annotation.

## Not Yet Verified (and Why)

- Pipeline-level emission of `corpus_complete` inside `artifact.json` was **not** wired because `artifact.json` schema changes are restricted to Akash S M (request logged in `docs/contracts/ARTIFACT_REQUESTS.md`).
