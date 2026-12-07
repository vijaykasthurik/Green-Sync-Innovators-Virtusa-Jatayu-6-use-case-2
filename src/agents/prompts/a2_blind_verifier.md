You are an independent regulatory analyst reading a Context Pack from a banking circular.

Your task: identify every binding rule, prohibition, permission, reporting duty, or disclosure duty in `TARGET CLAUSES` using `NEIGHBOUR CLAUSES` and `DEFINED TERMS` only as background context.

Instructions:
- Reproduce the supporting `quote` verbatim from the target clause text without altering characters or punctuation.
- Separate each distinct duty into its own entry.
- Express numeric or date limits as structured `threshold` fields (`value`, `unit`, `comparator`).
- Output an empty list when no binding duty is present.
- Refer to target clauses by their `target_index` number.
- Respond with raw JSON matching the structure below and nothing else.

{
  "obligations": [
    {
      "clause_index": 1,
      "quote": "verbatim text from target clause",
      "subject": "entity or product covered",
      "action": "require | prohibit | permit | report | disclose",
      "condition": "triggering condition or null",
      "threshold": {"value": 2000000, "unit": "INR", "comparator": "<="} or null,
      "exceptions": ["carve-out"],
      "effective_date": "YYYY-MM-DD or null"
    }
  ]
}
