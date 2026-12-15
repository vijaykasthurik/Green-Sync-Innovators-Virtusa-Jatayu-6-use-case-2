import clsx from 'clsx';
import { AnimatePresence, motion } from 'framer-motion';
import { ArrowLeft, ArrowRight, Check, Lock, ShieldAlert, X } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useChanges, useDecision, useRun } from '@/api/queries';
import type { Change } from '@/api/types';
import { Button, EmptyState, ErrorCard, LoadingBlock, PageHeader, Pill } from '@/components/ui';
import { fmtDateTime } from '@/lib/format';

const GROUPS: { type: Change['type']; label: string }[] = [
  { type: 'policy', label: 'Update bank policy' },
  { type: 'rule', label: 'Update system rule' },
  { type: 'mismatch', label: 'Fix mismatch between policy and rule' },
  { type: 'conflict', label: 'Resolve conflict with a requirement in force' },
];

function DecisionForm({ runId, change }: { runId: string; change: Change }) {
  const [note, setNote] = useState('');
  const [which, setWhich] = useState<'approve' | 'reject' | null>(null);
  const m = useDecision(runId);
  const submit = (decision: 'approve' | 'reject') => {
    setWhich(decision);
    m.mutate({ changeId: change.id, decision, note });
  };
  if (!change.can_decide) {
    return (
      <p className="flex items-start gap-2 rounded-lg bg-subtle px-3 py-2 text-sm text-ink-700">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-ink-500" aria-hidden /> {change.cannot_decide_reason}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <label htmlFor={`note-${change.id}`} className="block text-sm font-medium text-ink-900">
        Note for the record <span className="font-normal text-ink-500">(optional)</span>
      </label>
      <textarea
        id={`note-${change.id}`}
        value={note}
        onChange={(e) => setNote(e.target.value)}
        rows={2}
        maxLength={2000}
        className="w-full rounded-lg border border-line px-3 py-2 text-base"
        placeholder="Why you approve or reject this change"
      />
      {m.isError && (
        <p role="alert" className="text-sm text-danger">
          {isApiError(m.error) ? m.error.message : 'The decision could not be saved. Nothing was recorded.'}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" icon={Check} loading={m.isPending && which === 'approve'} disabled={m.isPending} onClick={() => submit('approve')}>
          Approve
        </Button>
        <Button variant="danger" icon={X} loading={m.isPending && which === 'reject'} disabled={m.isPending} onClick={() => submit('reject')}>
          Reject
        </Button>
      </div>
    </div>
  );
}

function ChangeCard({ runId, c }: { runId: string; c: Change }) {
  const last = c.history[c.history.length - 1];
  return (
    <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm text-ink-500">{c.id} · {c.target}</div>
          <h3 className="mt-0.5 text-lg font-semibold text-ink-900">{c.title}</h3>
        </div>
        {c.state === 'pending' ? (
          <Pill tone="review" icon={ShieldAlert} tip="Nothing changes until a person approves it, and even then only through the bank’s change process.">
            Needs your approval before anything changes
          </Pill>
        ) : (
          <Pill tone={c.state === 'approved' ? 'success' : 'neutral'}>{c.state === 'approved' ? 'Approved — recorded' : 'Rejected — recorded'}</Pill>
        )}
      </div>

      {(c.before || c.after) && (
        <div className="mt-4 grid items-stretch gap-3 sm:grid-cols-[1fr_auto_1fr]">
          <div className="rounded-lg border border-line bg-subtle p-3">
            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">Now</div>
            <div className="text-ink-900">{c.before ?? 'Not stated'}</div>
          </div>
          <ArrowRight className="hidden h-5 w-5 self-center text-ink-500 sm:block" aria-hidden />
          <div className="rounded-lg border border-accent/20 bg-accent-soft p-3">
            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-accent">Should be</div>
            <div className="text-ink-900">{c.after ?? 'Not stated'}</div>
          </div>
        </div>
      )}
      {c.why && <p className="mt-3 text-sm text-ink-700">{c.why}</p>}
      {c.evidence_quote && (
        <blockquote className="mt-4 rounded-lg border-l-4 border-accent bg-white px-4 py-2 text-sm text-ink-700">
          <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-ink-500">From the circular{c.page ? `, page ${c.page}` : ''}</span>“{c.evidence_quote}”
        </blockquote>
      )}
      <div className="mt-3 flex flex-wrap gap-2 text-sm">
        {c.requirement_ids.map((rid) => (
          <Link key={rid} to={`/runs/${encodeURIComponent(runId)}?r=${encodeURIComponent(rid)}`} className="rounded-md border border-line px-2 py-0.5 text-accent hover:bg-accent-soft">
            Requirement {rid}
          </Link>
        ))}
        {c.review_reasons.map((r) => (
          <span key={r} className="rounded-md bg-neutral-bg px-2 py-0.5 text-ink-700">{r}</span>
        ))}
      </div>

      <div className="mt-5 border-t border-line pt-4">
        <AnimatePresence mode="wait" initial={false}>
          {last ? (
            <motion.div key="done" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className={clsx('rounded-lg p-3 text-sm', last.decision === 'approved' ? 'bg-success-bg' : 'bg-neutral-bg')}>
              <p className="font-medium text-ink-900">{last.message}</p>
              <p className="mt-1 text-ink-700">
                {last.decision === 'approved' ? 'Approved' : 'Rejected'} by {last.by} · {fmtDateTime(last.at)}
                {last.audit_hash && <> · sealed in the audit record <span className="font-mono">{last.audit_hash.slice(0, 12)}</span></>}
              </p>
              {last.note && <p className="mt-1 text-ink-700">Note: {last.note}</p>}
            </motion.div>
          ) : (
            <motion.div key="form" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <DecisionForm runId={runId} change={c} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </motion.li>
  );
}

export default function Changes() {
  const { id = '' } = useParams();
  const run = useRun(id);
  const ch = useChanges(id, run.data?.status);
  if (run.isLoading || ch.isLoading) return <LoadingBlock label="Loading suggested changes" />;
  if (run.isError) return <ErrorCard message={run.error.message} onRetry={() => void run.refetch()} />;
  if (ch.isError) return <ErrorCard message={ch.error.message} onRetry={() => void ch.refetch()} />;
  const items = ch.data?.items ?? [];
  return (
    <div>
      <Link to={`/runs/${id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-ink-500 hover:text-ink-900">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Back to results
      </Link>
      <PageHeader
        title="Suggested changes"
        subtitle={`${run.data?.display_name ?? ''} — a person approves every change. Approving records the decision; the rule itself is updated through the bank’s change process.`}
      />
      {items.length === 0 ? (
        <EmptyState title="No changes were suggested for this circular." action={<Link to={`/runs/${id}`}><Button>Back to results</Button></Link>} />
      ) : (
        <div className="space-y-8">
          {GROUPS.map((g) => {
            const list = items.filter((c) => c.type === g.type);
            if (!list.length) return null;
            return (
              <section key={g.type}>
                <h2 className="mb-3 text-lg font-semibold">
                  {g.label} <span className="num font-normal text-ink-500">{list.length}</span>
                </h2>
                <ul className="space-y-4">
                  {list.map((c) => (
                    <ChangeCard key={c.id} runId={id} c={c} />
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
