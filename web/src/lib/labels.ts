const EXACT_LABELS: Record<string, string> = {
  // Comparison statuses / reasons
  not_compared_missing_policy: 'No policy clause to compare',
  not_compared_missing_rule: 'No matching system rule',
  not_compared_missing_both: 'No policy clause and no rule',
  not_compared_missing_reference: 'Reference document not included',
  not_compared_skipped: 'Skipped – obligation not verified',
  skipped: 'Not compared – the check stopped first',
  not_recorded: 'Not recorded by this check',
  compared: 'Compared',
  '[]': 'Same – no difference',
  compared_no_difference: 'Same – no difference',

  // Diff types
  action_differs: 'Action differs',
  threshold_moved: 'Threshold changed',
  threshold_differs: 'Threshold differs',
  condition_absent: 'Condition missing',
  condition_differs: 'Condition differs',
  date_differs: 'Date differs',
  effective_date_differs: 'Date differs',
  subject_differs: 'Subject differs',
  exception_differs: 'Exception differs',
  exceptions_differs: 'Exceptions differ',

  // Obligation statuses & review
  VERIFIED: 'Verified',
  DISPUTED: 'Disputed',
  QUARANTINED: 'Quarantined',
  requires_review: 'Needs human review',
  l3_disputed_a5_applies: 'Disputed – adjudicator says it applies',
  l3_disputed_a5_does_not_apply: 'Disputed – adjudicator says it does not apply',
  l3_disputed_a5_uncertain: 'Disputed – adjudicator uncertain',

  // C1 / C2 / C4 checks
  grounded: 'Grounded',
  rejected: 'Rejected',
  agree: 'Agree',
  agreed: 'Agree',
  disagree: 'Disagree',
  applies: 'Applies',
  does_not_apply: 'Does not apply',
  uncertain: 'Uncertain',

  // Match / change types
  semantic: 'Semantic match',
  exact: 'Exact match',
  lexical: 'Lexical match',
  rule_change: 'Rule change',
  policy_change: 'Policy change',
  new_obligation: 'New obligation',
  clarification: 'Clarification',
  no_match: 'No matching rule',

  // Run statuses
  succeeded: 'Succeeded',
  failed: 'Failed',
  cancelled: 'Cancelled',
  running: 'Running',
  queued: 'Queued',
  starting: 'Starting',
};

function toTitleCase(raw: string): string {
  return raw
    .replace(/[_-]+/g, ' ')
    .trim()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Map a raw enum/reason string to a human label, falling back to Title Case. */
export function humanLabel(raw: string | null | undefined): { label: string; raw: string | null; unmapped: boolean } {
  if (raw == null || raw === '') return { label: '—', raw: null, unmapped: false };
  const key = raw.trim();
  const exact = EXACT_LABELS[key];
  if (exact) return { label: exact, raw: key, unmapped: false };
  if (key.startsWith('not_compared_')) {
    const rest = key.slice('not_compared_'.length).replace(/_/g, ' ').trim();
    return { label: `Not compared – ${rest}`, raw: key, unmapped: true };
  }
  return { label: toTitleCase(key), raw: key, unmapped: true };
}

/** Convert raw clause ids like "UPLOAD-8a7eef59::7" or "UPLOAD-xxxx::annex-summary" into human labels. */
export function humanClause(rawClause: string | null | undefined, page?: number | null): string {
  if (!rawClause) return page != null ? `Page ${page}` : 'Unassigned clause';
  let clean = rawClause.trim();
  const sep = clean.indexOf('::');
  if (sep !== -1) clean = clean.slice(sep + 2);
  if (!clean) return page != null ? `Page ${page}` : 'Clause';

  if (clean.toLowerCase().startsWith('clause ')) {
    return `Clause ${clean.slice(7).trim()}`;
  }
  if (clean.toLowerCase().startsWith('annex')) {
    const rest = clean.slice(5).replace(/^[-_:]+/, '').replace(/[-_]+/g, ' ').trim();
    return rest ? `Annex – ${toTitleCase(rest)}` : 'Annex';
  }
  if (clean.includes('::')) {
    const parts = clean.split('::').filter(Boolean);
    if (parts.length === 2) return `Clause ${parts[0]}(${parts[1]})`;
    return `Clause ${parts.join('.')}`;
  }
  if (/^\d+[a-z]?$/i.test(clean)) return `Clause ${clean}`;
  return `Clause ${toTitleCase(clean)}`;
}

/** Replace embedded UPLOAD-xxxx::... ids inside narrative/debate text with human clause labels. */
export function replaceRawIdsInText(text: string): string {
  return text.replace(/UPLOAD-[0-9a-zA-Z_-]+::[^\s,.;)]+/g, (m) => humanClause(m));
}
