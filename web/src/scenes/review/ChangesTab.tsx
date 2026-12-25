import clsx from 'clsx';
import { ArrowRight, Check, Lock, ShieldAlert, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useDecision, useRun } from '@/api/queries';
import { useChangesS } from '@/api/studio';
import type { Change } from '@/api/types';
import { fmtDateTime } from '@/lib/format';
import { humanLabel } from '@/lib/labels';
import { reviewUrl } from '@/lib/routes';
import { Btn, Empty, Failure, Label, Loading, Mono, useWait } from '@/ui/kit';
import { RuleDraftPanel } from './RuleDraftPanel';
import { RulesUsed } from './RulesUsed';

function parseStructuredDiff(curRaw: string | null | undefined, reqRaw: string | null | undefined) {
  const tryParse = (s: string | null | undefined): Record<string, unknown> | null => {
    if (!s) return null;
    try {
      const v = JSON.parse(s);
      return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
    } catch {
      return null;
    }
  };
  const cObj = tryParse(curRaw);
  const rObj = tryParse(reqRaw);
  if (cObj || rObj) {
    const keys = Array.from(new Set([...Object.keys(cObj ?? {}), ...Object.keys(rObj ?? {})]));
    const rows = keys
      .map((k) => ({ field: humanLabel(k).label, cur: cObj?.[k], req: rObj?.[k] }))
      .filter((row) => JSON.stringify(row.cur) !== JSON.stringify(row.req));
    if (rows.length) return rows;
  }
  return [{ field: 'State', cur: curRaw ?? '—', req: reqRaw ?? '—' }];
}

function IntentCard({ runId, c }: { runId: string; c: Change }) {
  const nav = useNavigate();
  const [note, setNote] = useState('');
  const [which, setWhich] = useState<'approve' | 'reject' | null>(null);
  const [showMoreWhy, setShowMoreWhy] = useState(false);
  const m = useDecision(runId);
  const last = c.history[c.history.length - 1];
  const typeLabel = humanLabel(c.type_label ?? `${c.type}_change`).label;
  const diffRows = parseStructuredDiff(c.current_state_raw, c.required_state_raw);

  return (
    <article id={c.id} className="rounded-[12px] border border-line bg-white p-5">
      {/* Header */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs font-medium text-ink">
          {typeLabel}
        </span>
        <Mono className="text-sm font-medium text-ink">{c.id}</Mono>
        <Mono className="text-xs text-ink-2">{c.target}</Mono>
        <span className="ml-auto flex flex-wrap gap-1.5">
          {c.needs_approval && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
              <ShieldAlert className="h-3 w-3 text-warn" aria-hidden />
              <span>Human review required</span>
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
            Auto-pass off
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
            Not executable
          </span>
        </span>
      </div>

      {/* Before -> After structured diff (only value text keeps red strike / green) */}
      <div className="mt-4 rounded-[10px] border border-line bg-white p-4">
        <Label className="mb-2.5">Before → After (structured diff)</Label>
        <div className="divide-y divide-hair">
          {diffRows.map((row, i) => (
            <div key={i} className="grid grid-cols-[120px_minmax(0,1fr)_24px_minmax(0,1fr)] items-center gap-3 py-2 text-xs first:pt-0 last:pb-0">
              <span className="font-medium text-ink-2">{row.field}</span>
              <span className="mono break-words text-bad-ink line-through">
                {row.cur == null ? '—' : typeof row.cur === 'object' ? JSON.stringify(row.cur) : String(row.cur)}
              </span>
              <ArrowRight className="mx-auto h-4 w-4 text-ink-3" aria-hidden />
              <span className="mono break-words font-medium text-ok-ink">
                {row.req == null ? '—' : typeof row.req === 'object' ? JSON.stringify(row.req) : String(row.req)}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Evidence quote + obligation links */}
      {c.evidence_quote && (
        <blockquote className="mt-4 rounded-[10px] border border-line bg-ivory-light px-4 py-3 text-sm text-ink">
          <p>“{c.evidence_quote}”</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-ink-2">
            <Mono>p{c.page ?? '—'}</Mono>
            {c.requirement_ids.map((rid) => (
              <button
                key={rid}
                type="button"
                onClick={() => nav(reviewUrl(runId, 'obligations', rid))}
                className="mono text-black hover:underline"
              >
                {rid}
              </button>
            ))}
          </div>
        </blockquote>
      )}

      {/* AI explanation collapsed to 3 lines */}
      {c.why && (
        <div className="mt-4 rounded-[10px] border border-line bg-white p-3.5">
          <Label className="mb-1">AI explanation (check against the diff above)</Label>
          <p className={clsx('text-sm leading-relaxed text-ink-2', !showMoreWhy && 'line-clamp-3')}>{c.why}</p>
          {c.why.length > 180 && (
            <button
              type="button"
              onClick={() => setShowMoreWhy((v) => !v)}
              className="mt-1 text-xs font-medium text-black hover:underline"
            >
              {showMoreWhy ? 'Show less' : 'Show more'}
            </button>
          )}
        </div>
      )}

      {/* Review reasons as neutral pills with dot */}
      {c.review_codes.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-ink-3">Review reasons:</span>
          {c.review_codes.map((r) => (
            <span
              key={r}
              title={r}
              className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-warn" aria-hidden />
              <span>{humanLabel(r).label}</span>
            </span>
          ))}
        </div>
      )}

      {/* Footer: maker-checker info banner + decision controls */}
      <div className="mt-4 border-t border-hair pt-4">
        {last ? (
          <div className="rounded-[10px] border border-line bg-ivory-light p-3.5 text-sm">
            <p className="flex items-center gap-2 font-medium text-ink">
              <span className={clsx('h-2 w-2 rounded-full', last.decision === 'approved' ? 'bg-ok' : 'bg-ink-300')} aria-hidden />
              <span>Decision recorded — {last.decision}. The live rule has not changed.</span>
            </p>
            <Mono className="mt-1 block text-xs text-ink-2">
              by {last.by} · {fmtDateTime(last.at)} · C6 seal {last.audit_hash?.slice(0, 16)}
            </Mono>
            {last.note && <p className="mt-1 text-sm text-ink-2">Note: {last.note}</p>}
            {last.decision === 'approved' && <RuleDraftPanel runId={runId} changeId={c.id} />}
          </div>
        ) : c.can_decide ? (
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-[240px] flex-1">
              <label htmlFor={`n-${c.id}`} className="label mb-1 block">Decision note</label>
              <input
                id={`n-${c.id}`}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={2000}
                className="h-10 w-full rounded-[10px] border border-line bg-white px-3 text-sm outline-none focus:border-pine"
                placeholder="Reason for the audit record"
              />
            </div>
            <Btn
              kind="primary"
              icon={Check}
              busy={m.isPending && which === 'approve'}
              disabled={m.isPending}
              onClick={() => {
                setWhich('approve');
                m.mutate({ changeId: c.id, decision: 'approve', note });
              }}
            >
              Accept
            </Btn>
            <Btn
              kind="solid"
              icon={X}
              busy={m.isPending && which === 'reject'}
              disabled={m.isPending}
              onClick={() => {
                setWhich('reject');
                m.mutate({ changeId: c.id, decision: 'reject', note });
              }}
            >
              Reject
            </Btn>
          </div>
        ) : (
          <div className="flex items-center gap-2.5 rounded-[10px] border border-line bg-ivory-light px-3.5 py-2.5 text-sm text-ink-2">
            <Lock className="h-4 w-4 shrink-0 text-ink-2" strokeWidth={1.75} />
            <span>{c.cannot_decide_reason}</span>
          </div>
        )}
        {m.isError && (
          <p role="alert" className="mt-2 text-sm text-bad-ink">
            {isApiError(m.error) ? m.error.message : 'Decision not saved.'}
          </p>
        )}
      </div>
    </article>
  );
}

export function ChangesTab({ runId }: { runId: string }) {
  const run = useRun(runId);
  const ch = useChangesS(runId, run.data?.status);
  const wait = useWait(ch.isLoading);
  // A link from a home screen names the change it is about.
  const { hash } = useLocation();
  const ready = !wait && ch.isSuccess;
  useEffect(() => {
    if (ready && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [ready, hash]);
  if (wait) return <Loading wait={wait} label="Loading changes" />;
  if (ch.isError) return <Failure message={ch.error.message} onRetry={() => void ch.refetch()} />;
  const items = ch.data?.items ?? [];
  return (
    <div className="space-y-4">
      {run.data && <RulesUsed reference={run.data.reference} />}
      {items.length ? items.map((c) => <IntentCard key={c.id} runId={runId} c={c} />) : <Empty title="No change intents were drafted in this run." />}
    </div>
  );
}
