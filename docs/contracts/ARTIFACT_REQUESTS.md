# Artifact Key Requests — Denipal

Requested additions to `artifact.json` (not added directly; owned by Akash S M):

| Key | Type | Milestone | Why Needed |
|---|---|---|---|
| `corpus_complete` | `bool` | D3 | Surfaces whether every outgoing reference in the analysed document/policy resolved within the loaded corpus. |
| `missing_references` | `list[str]` | D3 | Exact names of unresolved circulars, directions, paragraphs, or annexures when `corpus_complete` is `false`. |
| `negative_confirmation` | `dict[str, str]` | D4 | Maps obligation/comparison IDs to one of `absent_confirmed`, `absent_unconfirmed`, or `not_searched` plus human-readable label. |
| `table_extraction_status` | `list[dict]` | D5 | Records DPI refusals (`table_not_extracted: insufficient_resolution`) and column-corroboration refusals (`structure_confidence: low`) per table region. |
