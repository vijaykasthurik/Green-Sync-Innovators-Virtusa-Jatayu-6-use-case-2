import { FilePlus2 } from 'lucide-react';
import { isApiError } from '@/api/client';
import { useCreateRuleDraft, useRuleDraft } from '@/api/queries';
import { fmtDateTime } from '@/lib/format';
import { Btn, Failure, Label, Mono, Skel } from '@/ui/kit';

function RuleText({ title, text }: { title: string; text: string | null | undefined }) {
  return (
    <div className="rounded-[10px] border border-line bg-white p-3">
      <div className="mb-1 text-xs font-medium text-ink-2">{title}</div>
      <Mono className="block break-words text-xs text-ink">{text ?? 'Not recorded'}</Mono>
    </div>
  );
}

/**
 * The second decision after accepting a change: does this rule become a draft?
 * Every state, reason and permission here is the API's answer.
 */
export function RuleDraftPanel({ runId, changeId }: { runId: string; changeId: string }) {
  const q = useRuleDraft(runId, changeId);
  const create = useCreateRuleDraft(runId, changeId);

  if (q.isLoading) return <Skel className="mt-3 h-24" />;
  if (q.isError || !q.data) {
    return (
      <div className="mt-3">
        <Failure message={`Whether a rule can be drafted is not known: ${q.error?.message ?? 'no answer'}`} onRetry={() => void q.refetch()} />
      </div>
    );
  }
  const d = q.data;
  if (d.state === 'not_accepted') return null;
  if (d.state === 'unavailable') {
    return (
      <div className="mt-3">
        <Failure message={d.reason ?? 'Whether a rule can be drafted is not known.'} onRetry={() => void q.refetch()} />
      </div>
    );
  }
  if (d.state === 'refused') {
    return (
      <section aria-label="Rule draft" className="mt-3 rounded-[10px] border border-warn-border bg-warn-bg p-3.5 text-sm text-warn-ink">
        <p className="font-medium">The change was accepted. No rule draft could be generated.</p>
        <p className="mt-1">{d.reason ?? 'The reason was not reported.'}</p>
      </section>
    );
  }

  const created = d.state === 'created';
  return (
    <section aria-label="Rule draft" className="mt-3 space-y-3 rounded-[10px] border border-line bg-ivory-light p-3.5">
      <div>
        <Label>
          {created ? 'Rule draft created' : 'Proposed rule draft — not created yet'}
        </Label>
        <p className="mt-1 text-sm text-ink-2">
          {created ? (
            <>
              <Mono>{d.rule_id} v{d.version}</Mono> · status {d.rule_status ?? 'not reported'} · {d.created_at ? fmtDateTime(d.created_at) : 'time not recorded'}
            </>
          ) : (
            <>
              Creating <Mono>{d.rule_id} v{d.version}</Mono> does not change the live rule. It still needs a backtest, three signatures, a shadow run and a staged rollout.
            </>
          )}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <RuleText title={`Starts from v${d.parent_version ?? '?'}`} text={d.parent_dsl} />
        <RuleText title={`Draft v${d.version ?? '?'}`} text={d.dsl} />
      </div>
      <p className="text-xs text-ink-2">
        From finding <Mono>{d.finding_id}</Mono>, circular <Mono>{d.source_circular ?? 'not recorded'}</Mono>: “{d.source_quote ?? 'no quote recorded'}”
      </p>
      {d.note && <p className="text-xs text-warn-ink">{d.note}</p>}
      {!created && d.can_create && (
        <Btn
          kind="primary"
          icon={FilePlus2}
          busy={create.isPending}
          onClick={() => create.mutate({ dsl: d.dsl ?? '', parent_version: d.parent_version ?? 0 })}
        >
          Create this draft
        </Btn>
      )}
      {!created && !d.can_create && <p className="text-sm text-ink-2">{d.cannot_create_reason}</p>}
      {create.isError && (
        <p role="alert" className="text-sm text-bad-ink">
          {isApiError(create.error) ? create.error.message : 'The draft was not created.'}
        </p>
      )}
    </section>
  );
}
