import type { RunSummary } from '@/api/types';
import { Mono } from '@/ui/kit';

/** Which live rules a run compared with. "None", "not recorded" and a list all read differently. */
export function RulesUsed({ reference }: { reference: RunSummary['reference'] }) {
  if (reference.rules_reason) {
    return (
      <p role="status" className="rounded-[10px] border border-warn-border bg-warn-bg px-3.5 py-2.5 text-sm text-warn-ink">
        This run compared the circular with no live rule: {reference.rules_reason}.
      </p>
    );
  }
  const used = reference.rules_used;
  if (!used?.length) {
    return <p className="text-xs text-ink-2">The live rule versions this run used were not recorded.</p>;
  }
  return (
    <p className="text-xs text-ink-2">
      Live rules compared:{' '}
      {used.map((r, i) => (
        <span key={r.rule_id}>
          {i > 0 && ' · '}
          <Mono>{r.rule_id} v{r.version}</Mono>
          {r.share != null && r.share < 100 && ` (live for ${r.share}% of customers)`}
        </span>
      ))}
    </p>
  );
}
