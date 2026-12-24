# Artifact key requests

`artifact.json` keys are added by Akash S M only. Requests from other branches go here.

## Sudharsan E (`feat/rollout-engine`)

**No new key is requested.** The five reserved keys `backtest`, `impact`, `gate2`, `shadow` and `rollout` are
now filled by `src/api/lifecycle_artifact.py`. The pipeline still writes them as null. They are filled later,
in every finished run that read the circular a rule version cites, whenever that version is backtested,
signed, put in shadow, moved or rolled back.

| Key | Holds | Null means |
|---|---|---|
| `backtest` | The backtest result with `status` `completed`, or `status` `refused` and a `reason` | not backtested |
| `impact` | The impact result with `gate` and `blocked_by` | not computed |
| `gate2` | The signatures, `status`, `waiting_for` and `blocked_by` | nobody has signed |
| `shadow` | Counts, `coverage_met`, `coverage_reason` and `differences_url` | never in shadow |
| `rollout` | Stage, monitors, cohort and `blocked_by`, or `status` `retired` after a rollback | never live |

Each value also has `rule_id`, `version` and `updated_at`. It is a copy taken at that moment. The rule store and
the lifecycle ledger remain the source of truth, and the API serves the current state.

### One change requested

| Key | Now | Requested | Why |
|---|---|---|---|
| the five above | one object | a list, one object per rule version | A circular can change more than one rule. Today the last version acted on replaces the others. |

This changes the shape of `RunSummary` in `src/api/schemas.py`, `src/api/readmodels.py`, the pipeline's initial
values and the two generated web files, so it should be one commit by the owner. Until then, a screen that
needs every rule should use the lifecycle API.

> **Correction, 24 December 2026. This request is withdrawn.** The five keys now keep every rule version without a change to the
> schema. Each holds `{"versions": {"RULE-ID@version": {...}}}`, and each entry has the fields in the table
> above. No key was added to `artifact.json`.

## Denipal (`feat/doc-and-users`)

Requested additions to `artifact.json` (not added directly; owned by Akash S M):

| Key | Type | Milestone | Why Needed |
|---|---|---|---|
| `corpus_complete` | `bool` | D3 | Surfaces whether every outgoing reference in the analysed document/policy resolved within the loaded corpus. |
| `missing_references` | `list[str]` | D3 | Exact names of unresolved circulars, directions, paragraphs, or annexures when `corpus_complete` is `false`. |
| `negative_confirmation` | `dict[str, str]` | D4 | Maps obligation/comparison IDs to one of `absent_confirmed`, `absent_unconfirmed`, or `not_searched` plus human-readable label. |
| `table_extraction_status` | `list[dict]` | D5 | Records DPI refusals (`table_not_extracted: insufficient_resolution`) and column-corroboration refusals (`structure_confidence: low`) per table region. |
