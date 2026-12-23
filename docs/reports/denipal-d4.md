# Milestone D4 Report — Negative Confirmation

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (`data/corpus/manifest.json`, `docs/corpus/MANIFEST.md`, and `src/knowledge/confirm.py` added beside Akash S M's files)

## What Was Built

- `data/corpus/manifest.json` and `docs/corpus/MANIFEST.md`: Real SHA-256 digests and page counts computed via `pymupdf` from the 5 policy/reference PDFs present in `tests/fixtures/track_a/pdfs/`, with ingestion date and covered subject areas.
- `src/knowledge/confirm.py`:
  - `negative_confirmation(obligation, corpus, ...)` returning one of three verdicts:
    - `absent_confirmed` — subject area covered by the manifest and obligation not present
    - `absent_unconfirmed` — not found, but subject area not covered by the manifest
    - `not_searched` — corpus, index, embedder, or search unavailable
  - `VERDICT_LABELS` maps each verdict to plain-language display wording.
  - `load_manifest()` validates `data/corpus/manifest.json`.
- `docs/contracts/ARTIFACT_REQUESTS.md`: Requests `negative_confirmation` key on `artifact.json`.
- `tests/test_knowledge/test_confirm.py`: Tests all three verdicts, `found=True` guard, and validates the committed manifest against the real fixture PDFs on disk.

## Not Yet Verified (and Why)

- Wiring `negative_confirmation` into the React UI was **not** done because `web/` belongs to Vijay / Akash S and `artifact.json` is frozen pending Akash S M's review of `docs/contracts/ARTIFACT_REQUESTS.md`.
