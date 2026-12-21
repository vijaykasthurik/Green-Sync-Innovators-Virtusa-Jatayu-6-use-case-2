import clsx from 'clsx';
import { Check, Lock, ScanLine, ShieldAlert, ShieldCheck, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useDecision, useRun } from '@/api/queries';
import { pageImage, useAuditS, useChangesS, useGaps, useMetrics, useObligations, useReviews } from '@/api/studio';
import type { Change, Obligation } from '@/api/types';
import { fmtDateTime, fmtDuration, fmtTime } from '@/lib/format';
import { Scene } from '@/shell/Shell';
import { Btn, Chip, Empty, Failure, Label, Mono, Skel, Tip } from '@/ui/kit';

const TABS = ['obligations', 'comparisons', 'changes', 'gaps', 'audit'] as const;
type Tab = (typeof TABS)[number];
const TAB_LABEL: Record<Tab, string> = { obligations: 'Obligations', comparisons: 'Comparisons', changes: 'Change intents', gaps: 'Gaps', audit: 'Audit' };
const STATUS: Record<Obligation['status'], 'ok' | 'warn' | 'bad'> = { VERIFIED: 'ok', DISPUTED: 'warn', QUARANTINED: 'bad' };

function thr(t: Obligation['threshold']): string {
  if (!t) return '—';
  return `${String(t.comparator ?? '')} ${String(t.value ?? '')} ${String(t.unit ?? '')}`.trim();
}

// ------------------------------------------------------------------ obligations tab

function ObligationRow({ o, active, onPick }: { o: Obligation; active: boolean; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} aria-current={active || undefined} className={clsx('w-full rounded-card border p-3 text-left transition-colors duration-200', active ? 'border-g2 bg-[#F5F3FF]' : 'border-hair bg-white hover:bg-mist')}>
      <div className="flex items-center gap-2">
        <Chip s={STATUS[o.status]} mono>{o.status}</Chip>
        <Mono className="text-xs text-ink-2">{o.id}</Mono>
        {o.requires_review && <Mono className="text-[11px] text-warn-ink">requires_review</Mono>}
        <Mono className="ml-auto text-xs text-ink-3">{o.clause ?? ''}{o.page ? ` · p${o.page}` : ''}</Mono>
      </div>
      <div className="mt-1.5 flex items-baseline gap-2">
        <Mono className="shrink-0 text-xs text-g2">{o.action ?? '—'}</Mono>
        <span className="truncate text-sm text-ink" title={o.subject ?? ''}>{o.subject ?? o.quote}</span>
      </div>
      <div className="mono mt-1.5 flex flex-wrap gap-x-3 text-[11px] text-ink-2">
        <span>threshold={thr(o.threshold)}</span>
        <span className={o.c1 === 'grounded' ? 'text-ok-ink' : o.c1 === 'rejected' ? 'text-bad-ink' : ''}>C1={o.c1}</span>
        <span className={o.c2 === 'disagree' ? 'text-bad-ink' : o.c2.startsWith('agree') ? 'text-ok-ink' : ''}>C2={o.c2}</span>
        {o.c4 && <span>C4={o.c4}</span>}
      </div>
    </button>
  );
}

function QuoteOnPage({ runId, o }: { runId: string; o: Obligation }) {
  const box = o.bboxes.find((b) => b.page === o.page) ?? o.bboxes[0];
  if (!box) return <p className="text-sm italic text-ink-3">no fragment bbox reported for this obligation</p>;
  const page = Number(box.page);
  const all = o.bboxes.filter((b) => b.page === page);
  const ys = all.flatMap((b) => [Number((b.bbox as number[])[1]), Number((b.bbox as number[])[3])]);
  const y0 = Math.max(0, Math.min(...ys) - 60);
  const y1 = Math.min(792, Math.max(...ys) + 60);
  return (
    <div className="overflow-hidden rounded-card border border-hair bg-white">
      <svg viewBox={`0 ${y0} 612 ${y1 - y0}`} className="w-full" role="img" aria-label={`Quote highlighted on page ${page}`}>
        <image href={pageImage(runId, page, 130)} x={0} y={0} width={612} height={792} />
        {all.map((b, i) => {
          const [x0 = 0, yy0 = 0, x1 = 0, yy1 = 0] = b.bbox as number[];
          return <rect key={i} x={x0 - 2} y={yy0 - 2} width={x1 - x0 + 4} height={yy1 - yy0 + 4} rx={2} fill="rgba(124,58,237,.10)" stroke="#7C3AED" strokeWidth={1.5} strokeDasharray={b.source === 'ocr' ? '4 3' : undefined} />;
        })}
      </svg>
      <Mono className="block border-t border-hair px-3 py-1.5 text-[11px] text-ink-2">page {page} · offsets [{o.char_start ?? '—'}–{o.char_end ?? '—'}] · {String(box.source)}{box.source === 'ocr' ? ' (OCR bbox position as reported by backend)' : ''}</Mono>
    </div>
  );
}

const FIELDS = ['subject', 'action', 'condition', 'threshold', 'exceptions', 'effective_date', 'quote'] as const;

function Diff({ o }: { o: Obligation }) {
  if (!o.a1 && !o.a2) return <p className="text-sm italic text-ink-3">no a1/a2 versions recorded (verified by agreement)</p>;
  const conflicts = new Set(o.field_conflicts.map((c) => String(c.field)));
  const show = (v: unknown) => (v === null || v === undefined || v === '' ? '∅' : typeof v === 'object' ? JSON.stringify(v) : String(v));
  return (
    <table className="mono w-full table-fixed text-[11px]">
      <thead className="text-ink-2"><tr><th className="w-24 py-1 text-left font-medium">field</th><th className="py-1 text-left font-medium">a1</th><th className="py-1 text-left font-medium">a2</th></tr></thead>
      <tbody>
        {FIELDS.map((f) => {
          const a = show(o.a1?.[f]);
          const b = show(o.a2?.[f]);
          const diff = conflicts.has(f) || a !== b;
          return (
            <tr key={f} className={clsx('border-t border-hair align-top', diff && 'bg-[#FFFBEB]')}>
              <td className="py-1 pr-2 text-ink-2">{f}{conflicts.has(f) && <span className="text-warn-ink"> ≠</span>}</td>
              <td className="break-words py-1 pr-2 text-ink">{a}</td>
              <td className="break-words py-1 text-ink">{b}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Detail({ runId, o }: { runId: string; o: Obligation }) {
  const d = o.debate as Record<string, unknown> | null;
  return (
    <div tabIndex={0} className="solid scroll-panel h-full min-h-0 space-y-5 p-5">
      <div>
        <div className="flex items-center gap-2"><Chip s={STATUS[o.status]} mono>{o.status}</Chip><Mono className="text-sm">{o.id}</Mono></div>
        <Mono className="mt-1 block break-all text-[11px] text-ink-3">{o.obligation_id}</Mono>
        <Mono className="block break-all text-[11px] text-ink-3">{o.clause_id}</Mono>
        {o.reason && <p className="mt-2 text-sm text-bad-ink">{o.reason}</p>}
      </div>
      <section>
        <Label className="mb-2">Quote · exact</Label>
        <blockquote className="border-l-2 border-g2 pl-3 text-sm text-ink">“{o.quote}”</blockquote>
      </section>
      {o.bboxes.length > 0 && <section><Label className="mb-2">On the page</Label><QuoteOnPage runId={runId} o={o} /></section>}
      <section>
        <Label className="mb-2">a1 vs a2 · field diff</Label>
        <Diff o={o} />
      </section>
      {d && (
        <section className="space-y-2">
          <div className="flex items-center justify-between"><Label>Debate · a3 / a4 → a5</Label>{o.a5_ruling && <Chip s={o.a5_ruling === 'applies' ? 'info' : 'warn'} mono>{o.a5_ruling}{o.a5_confidence != null ? ` · ${o.a5_confidence}` : ''}</Chip>}</div>
          {(['advocate_argument', 'challenger_argument', 'reasoning'] as const).map((k) => d[k] ? (
            <div key={k} className="rounded-card border border-hair p-3">
              <Mono className="text-[11px] text-ink-2">{k === 'advocate_argument' ? 'a3 advocate' : k === 'challenger_argument' ? 'a4 challenger' : 'a5 adjudicator'}</Mono>
              <p className="mt-1 text-sm text-ink">{String(d[k])}</p>
            </div>
          ) : null)}
        </section>
      )}
      <section>
        <Label className="mb-2">Technical</Label>
        <pre className="mono max-h-56 overflow-auto rounded-card bg-mist p-3 text-[11px] text-ink-2">{JSON.stringify({ c1: o.c1, c2: o.c2, c4: o.c4, risk_score: o.risk_score, verified_by: o.verified_by, can_auto_pass: o.can_auto_pass, min_confidence: o.min_confidence, source_kind: o.source_kind, effective_date: o.effective_date, rule_resolution: o.rule_resolution, change_ids: o.change_ids }, null, 2)}</pre>
      </section>
    </div>
  );
}

function ObligationsTab({ runId, oid }: { runId: string; oid?: string }) {
  const nav = useNavigate();
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const reviews = useReviews(runId);
  const [page, setPage] = useState<number | 'all'>('all');
  const total = run.data?.pages ?? 0;
  const list = useMemo(() => (obs.data ?? []).filter((o) => page === 'all' || o.page === page), [obs.data, page]);
  const sel = (obs.data ?? []).find((o) => o.id === oid) ?? null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (!sel || t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') return;
      const i = list.findIndex((o) => o.id === sel.id);
      const next = e.key === 'ArrowRight' ? list[i + 1] : e.key === 'ArrowLeft' ? list[i - 1] : undefined;
      if (next) nav(`/runs/${runId}/obligations/${next.id}`, { replace: true });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sel, list, nav, runId]);

  const reviewed = reviews.data ? Object.values(reviews.data.pages).filter(Boolean).length : 0;
  if (obs.isLoading) return <Skel className="h-full" />;
  if (obs.isError) return <Failure message={obs.error.message} onRetry={() => void obs.refetch()} />;
  return (
    <div className="grid h-full min-h-0 grid-cols-[200px_minmax(0,1fr)_minmax(0,1.15fr)] gap-3">
      <div className="solid flex min-h-0 flex-col p-3">
        <Label>Pages</Label>
        <Mono className="mt-1 text-xs text-ink-2">{reviewed} / {total} pages reviewed</Mono>
        <div className="mt-2 h-1 overflow-hidden rounded-full bg-mist"><div className="grad-fill h-full" style={{ width: `${total ? (reviewed / total) * 100 : 0}%` }} /></div>
        <div tabIndex={0} className="scroll-panel mt-3 min-h-0 flex-1 space-y-1">
          <button type="button" onClick={() => setPage('all')} className={clsx('mono flex w-full items-center justify-between rounded-chip px-2 py-1.5 text-xs', page === 'all' ? 'bg-ink text-white' : 'hover:bg-mist')}>all <span>{obs.data?.length ?? 0}</span></button>
          {Array.from({ length: total }, (_, i) => i + 1).map((p) => {
            const n = (obs.data ?? []).filter((o) => o.page === p).length;
            const done = !!reviews.data?.pages[p];
            return (
              <div key={p} className={clsx('flex items-center gap-1 rounded-chip', page === p && 'bg-[#F5F3FF]')}>
                <Tip content={done ? `reviewed by ${reviews.data?.by[p] ?? ''}` : 'mark page reviewed'}>
                  <button type="button" aria-pressed={done} aria-label={`Page ${p} reviewed`} onClick={() => reviews.set.mutate({ page: p, reviewed: !done })} className={clsx('flex h-5 w-5 shrink-0 items-center justify-center rounded-md border', done ? 'border-ok bg-ok text-white' : 'border-hair bg-white')}>
                    {done && <Check className="h-3 w-3" strokeWidth={3} />}
                  </button>
                </Tip>
                <button type="button" onClick={() => setPage(p)} className="mono flex flex-1 items-center justify-between px-1.5 py-1.5 text-xs">
                  <span>page {p}</span><span className="text-ink-3">{n}</span>
                </button>
                <Tip content="Open page inspector"><button type="button" onClick={() => nav(`/runs/${runId}/pages/${p}`)} className="rounded-md p-1 text-ink-3 hover:text-ink" aria-label={`Inspect page ${p}`}><ScanLine className="h-3.5 w-3.5" strokeWidth={1.5} /></button></Tip>
              </div>
            );
          })}
        </div>
      </div>
      <div className="flex min-h-0 flex-col gap-2">
        <Mono className="text-xs text-ink-2">{list.length} obligations{page !== 'all' ? ` on page ${page}` : ''}</Mono>
        <div tabIndex={0} className="scroll-panel min-h-0 flex-1 space-y-2 pr-1">
          {list.length === 0 && <Empty title={page === 'all' ? 'This run produced no obligations.' : 'No obligations on this page.'} />}
          {list.map((o) => <ObligationRow key={o.id} o={o} active={o.id === oid} onPick={() => nav(`/runs/${runId}/obligations/${o.id}`)} />)}
        </div>
      </div>
      {sel ? <Detail runId={runId} o={sel} /> : <div className="solid flex items-center justify-center p-6"><p className="text-sm text-ink-2">Select an obligation · <Mono>←/→</Mono> to step</p></div>}
    </div>
  );
}

// ------------------------------------------------------------------ comparisons

const PAIRS = [['circular_vs_policy', 'circular_vs_policy_status'], ['circular_vs_rule', 'circular_vs_rule_status'], ['policy_vs_rule', 'policy_vs_rule_status']] as const;

function PairCell({ status, diffs }: { status: string; diffs: { field?: string; kind?: string; left?: unknown; right?: unknown }[] }) {
  if (status !== 'compared') return <Chip s="idle" dashed mono>{status}</Chip>;
  if (!diffs.length) return <Chip s="ok" mono tip="compared — no structural differences">[]</Chip>;
  return (
    <div className="space-y-1">
      {diffs.map((d, i) => (
        <Tip key={i} content={<span className="mono">{String(d.field)}: {JSON.stringify(d.left)} → {JSON.stringify(d.right)}</span>}>
          <span tabIndex={0} className="mono mr-1 inline-block rounded-md border border-[#FECACA] bg-[#FEF2F2] px-1.5 py-0.5 text-[11px] text-[#B91C1C]">{String(d.kind)}</span>
        </Tip>
      ))}
    </div>
  );
}

function ComparisonsTab({ runId }: { runId: string }) {
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const m = useMetrics(runId);
  const rows = (obs.data ?? []).filter((o) => o.diff);
  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="grid grid-cols-3 gap-3">
        {PAIRS.map(([k]) => {
          const p = m.data?.comparisons[k];
          return (
            <div key={k} className="solid p-4">
              <Mono className="text-sm">{k}</Mono>
              {p ? (
                <div className="mono mt-2 grid grid-cols-3 gap-2 text-xs">
                  <div><div className="text-ink-3">compared</div><div className="text-lg font-light">{p.compared}</div></div>
                  <div><div className="text-ink-3">differences</div><div className={clsx('text-lg font-light', p.differences ? 'text-bad-ink' : 'text-ok-ink')}>{p.differences}</div></div>
                  <div><div className="text-ink-3">not_compared</div><div className="text-lg font-light text-ink-2">{p.not_compared}</div></div>
                </div>
              ) : <Skel className="mt-2 h-10" />}
              {p && Object.keys(p.statuses).filter((s) => s !== 'compared').map((s) => <Mono key={s} className="mt-1 block text-[11px] text-ink-3">{s} × {p.statuses[s]}</Mono>)}
            </div>
          );
        })}
      </div>
      <div tabIndex={0} className="solid scroll-panel min-h-0 flex-1">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-mist text-xs text-ink-2"><tr><th className="mono px-4 py-2 text-left font-medium">obligation</th>{PAIRS.map(([k]) => <th key={k} className="mono px-4 py-2 text-left font-medium">{k}</th>)}<th className="mono px-4 py-2 text-left font-medium">rule_resolution</th></tr></thead>
          <tbody>
            {rows.map((o) => {
              const d = o.diff as Record<string, unknown>;
              const rr = o.rule_resolution as Record<string, unknown> | null;
              return (
                <tr key={o.id} className="border-t border-hair align-top">
                  <td className="px-4 py-3"><Mono className="text-xs">{o.id}</Mono><div className="max-w-[260px] truncate text-xs text-ink-2" title={o.subject ?? ''}>{o.subject}</div></td>
                  {PAIRS.map(([k, st]) => <td key={k} className="px-4 py-3"><PairCell status={String(d[st] ?? 'compared')} diffs={(d[k] as { field?: string; kind?: string }[]) ?? []} /></td>)}
                  <td className="px-4 py-3"><Mono className={clsx('text-xs', rr?.matched ? 'text-ink' : 'text-ink-3')}>{rr ? (rr.matched ? String(rr.rule_id) : 'UNMATCHED') : '—'}</Mono>{rr?.matched_via ? <Mono className="block text-[11px] text-ink-3">{String(rr.matched_via)}</Mono> : null}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!rows.length && <Empty title="No comparisons in this run." />}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ change intents

const GAP: Record<Change['type'], string> = { policy: 'policy_redraft', rule: 'rule_change', mismatch: 'policy_vs_rule_drift', conflict: 'conflict' };

function Intent({ runId, c }: { runId: string; c: Change }) {
  const [note, setNote] = useState('');
  const [which, setWhich] = useState<'approve' | 'reject' | null>(null);
  const m = useDecision(runId);
  const last = c.history[c.history.length - 1];
  return (
    <article className="solid p-5">
      <div className="flex flex-wrap items-center gap-2">
        <Chip s="info" mono>{GAP[c.type]}</Chip>
        <Mono className="text-sm">{c.id}</Mono>
        <Mono className="text-xs text-ink-2">{c.target}</Mono>
        <span className="ml-auto flex gap-1.5">
          {c.needs_approval && <Chip s="warn" mono>human_review_required=true</Chip>}
          <Chip s="idle" mono>can_auto_pass=false</Chip>
          <Chip s="idle" mono>executable=false</Chip>
        </span>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-3">
        <div className="rounded-card border border-hair bg-mist p-3"><Label className="mb-1">current_state</Label><p className="mono text-sm text-ink">{c.current_state_raw ?? '∅'}</p></div>
        <div className="rounded-card border border-[#DDD6FE] bg-[#F5F3FF] p-3"><Label className="mb-1">required_state</Label><p className="mono text-sm text-ink">{c.required_state_raw ?? '∅'}</p></div>
      </div>
      {c.why && <p className="mt-3 text-sm text-ink-2">{c.why}</p>}
      {c.evidence_quote && <blockquote className="mt-3 border-l-2 border-g2 pl-3 text-sm text-ink">“{c.evidence_quote}” <Mono className="text-xs text-ink-3">p{c.page} · {c.requirement_ids.join(', ')}</Mono></blockquote>}
      {c.review_codes.length > 0 && <div className="mt-2 flex flex-wrap gap-1"><Mono className="text-[11px] text-ink-3">review_reasons:</Mono>{c.review_codes.map((r) => <Mono key={r} className="rounded-md bg-mist px-1.5 py-0.5 text-[11px] text-ink-2">{r}</Mono>)}</div>}
      <div className="mt-4 border-t border-hair pt-4">
        {last ? (
          <div className={clsx('rounded-card p-3 text-sm', last.decision === 'approved' ? 'bg-[#ECFDF5]' : 'bg-mist')}>
            <p className="text-ink">decision recorded — {last.decision}. The live rule is not changed by this system.</p>
            <Mono className="mt-1 block text-xs text-ink-2">by {last.by} · {fmtDateTime(last.at)} · C6 seal {last.audit_hash?.slice(0, 16)}</Mono>
            {last.note && <p className="mt-1 text-sm text-ink-2">note: {last.note}</p>}
          </div>
        ) : c.can_decide ? (
          <div className="flex items-end gap-3">
            <div className="flex-1">
              <label htmlFor={`n-${c.id}`} className="label mb-1 block">Note</label>
              <input id={`n-${c.id}`} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} className="h-10 w-full rounded-chip border border-hair px-3 text-sm outline-none focus:border-g2" placeholder="reason for the record" />
            </div>
            <Btn kind="grad" icon={Check} busy={m.isPending && which === 'approve'} disabled={m.isPending} onClick={() => { setWhich('approve'); m.mutate({ changeId: c.id, decision: 'approve', note }); }}>Accept</Btn>
            <Btn kind="danger" icon={X} busy={m.isPending && which === 'reject'} disabled={m.isPending} onClick={() => { setWhich('reject'); m.mutate({ changeId: c.id, decision: 'reject', note }); }}>Reject</Btn>
          </div>
        ) : (
          <p className="flex items-center gap-2 text-sm text-ink-2"><Lock className="h-4 w-4" strokeWidth={1.5} />{c.cannot_decide_reason}</p>
        )}
        {m.isError && <p role="alert" className="mt-2 text-sm text-bad-ink">{isApiError(m.error) ? m.error.message : 'Decision not saved.'}</p>}
      </div>
    </article>
  );
}

function ChangesTab({ runId }: { runId: string }) {
  const run = useRun(runId);
  const ch = useChangesS(runId, run.data?.status);
  if (ch.isLoading) return <Skel className="h-full" />;
  if (ch.isError) return <Failure message={ch.error.message} onRetry={() => void ch.refetch()} />;
  const items = ch.data?.items ?? [];
  return <div tabIndex={0} className="scroll-panel h-full min-h-0 space-y-3 pr-1">{items.length ? items.map((c) => <Intent key={c.id} runId={runId} c={c} />) : <Empty title="No change intents were drafted in this run." />}</div>;
}

// ------------------------------------------------------------------ gaps + audit

function GapsTab({ runId }: { runId: string }) {
  const run = useRun(runId);
  const g = useGaps(runId, run.data?.status);
  if (g.isLoading) return <Skel className="h-full" />;
  const flagged = g.data?.flagged_clauses ?? [];
  return (
    <div tabIndex={0} className="scroll-panel h-full min-h-0 space-y-3">
      <p className="text-sm text-ink-2">Clauses with obligation language where neither <Mono>a1</Mono> nor <Mono>a2</Mono> extracted an obligation — flagged by <Mono>C3_coverage</Mono> (<Mono>coverage_report.flagged_clauses</Mono>).</p>
      {flagged.length === 0 && <Empty title="C3_coverage flagged no clauses in this run." />}
      {flagged.map((f, i) => (
        <div key={i} className="solid p-4">
          <div className="flex items-center gap-2"><Chip s="warn" mono>{String(f.kind ?? 'missing')}</Chip><Mono className="text-sm">{String(f.clause ?? '')}</Mono><Mono className="text-xs text-ink-3">page {String(f.page ?? '—')}</Mono></div>
          <p className="mt-2 text-sm text-ink">“{String(f.quote ?? '')}”</p>
        </div>
      ))}
    </div>
  );
}

function AuditTab({ runId }: { runId: string }) {
  const a = useAuditS(runId);
  if (a.isLoading) return <Skel className="h-full" />;
  if (a.isError) return <Failure message={a.error.message} onRetry={() => void a.refetch()} />;
  const d = a.data;
  if (!d) return null;
  return (
    <div className="grid h-full min-h-0 grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] gap-3">
      <div className="solid flex min-h-0 flex-col">
        <div className={clsx('flex items-center gap-3 border-b border-hair p-4', d.verified === false && 'bg-[#FEF2F2]')}>
          {d.verified === false ? <ShieldAlert className="h-5 w-5 text-bad-ink" strokeWidth={1.5} /> : <ShieldCheck className="h-5 w-5 text-ok-ink" strokeWidth={1.5} />}
          <div><div className="text-sm text-ink">{d.verified ? 'verify_chain() = true' : d.verified === false ? `chain broken at seq ${d.break_at_seq}` : 'no audit log yet'}</div><Mono className="text-xs text-ink-2">{d.event_count} events · SHA-256 prev_event_hash chain{d.break_reason ? ` · ${d.break_reason}` : ''}</Mono></div>
        </div>
        <ol tabIndex={0} className="scroll-panel mono min-h-0 flex-1 text-[11px]">
          {d.events.map((e) => (
            <li key={e.seq} className={clsx('grid grid-cols-[40px_60px_96px_minmax(0,1fr)_110px_84px] gap-2 border-t border-hair px-4 py-1.5', d.break_at_seq === e.seq && 'bg-[#FEF2F2]')} title={e.what}>
              <span className="text-ink-3">#{e.seq}</span><span className="text-ink-3">{fmtTime(e.ts)}</span><span className="truncate text-g2">{e.actor}</span><span className="truncate text-ink">{e.action}<span className="text-ink-3"> · {e.span_id ?? ''}</span></span><span className="truncate text-ink-2">{e.outcome}</span><span className="truncate text-ink-3" title={e.seal}>{e.seal}</span>
            </li>
          ))}
        </ol>
      </div>
      <div className="solid flex min-h-0 flex-col">
        <div className="border-b border-hair p-4"><Label>Decisions & user actions</Label><Mono className="text-xs text-ink-2">user_actions.jsonl verified={String(d.user_actions_verified)}</Mono></div>
        <ol tabIndex={0} className="scroll-panel min-h-0 flex-1 text-sm">
          {d.user_actions.length === 0 && <li className="p-4 text-ink-2">No user actions for this run.</li>}
          {d.user_actions.map((u, i) => (
            <li key={i} className="border-t border-hair px-4 py-2">
              <div className="flex items-center justify-between gap-2"><Mono className="text-xs text-g2">{u.action}</Mono><Mono className="text-[11px] text-ink-3">{fmtDateTime(u.ts)}</Mono></div>
              <div className="text-sm text-ink">{u.user}</div>
              {u.detail && <div className="mono text-xs text-ink-2">{u.detail}</div>}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ scene

export default function RunReview() {
  const { id = '', oid } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const run = useRun(id, true);
  const tab: Tab = oid ? 'obligations' : (TABS as readonly string[]).includes(sp.get('tab') ?? '') ? (sp.get('tab') as Tab) : 'obligations';
  const r = run.data;
  useEffect(() => {
    if (r && ['queued', 'starting', 'running'].includes(r.status)) nav(`/runs/${id}/live`, { replace: true });
  }, [r, id, nav]);
  if (run.isError) return <Scene><Failure message={run.error.message} onRetry={() => void run.refetch()} /></Scene>;
  return (
    <Scene>
      <div className="flex h-full min-h-0 flex-col gap-3">
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Chip s={r?.status === 'succeeded' ? 'ok' : r?.status === 'failed' ? 'bad' : 'idle'} mono>{r?.status ?? '…'}</Chip>
              <Mono className="truncate text-xs text-ink-2">trace_id={r?.check_id} · run_id={id} · {fmtDuration(r?.duration_s)}</Mono>
            </div>
            <h1 className="mt-1 truncate text-xl" title={r?.display_name}>{r?.display_name ?? '…'}</h1>
          </div>
          <div className="flex items-center gap-2">
            <Btn size="sm" kind="ghost" onClick={() => nav(`/runs/${id}/live`)}>Pipeline replay</Btn>
            <Btn size="sm" kind="ghost" icon={ScanLine} onClick={() => nav(`/runs/${id}/pages/1`)}>Page inspector</Btn>
          </div>
        </div>
        <div role="tablist" aria-label="Run views" className="flex shrink-0 gap-1 border-b border-hair">
          {TABS.map((t) => (
            <button key={t} role="tab" type="button" aria-selected={tab === t} onClick={() => (oid ? nav(`/runs/${id}?tab=${t}`) : setSp({ tab: t }, { replace: true }))} className={clsx('relative px-4 py-2.5 text-sm transition-colors', tab === t ? 'text-ink' : 'text-ink-2 hover:text-ink')}>
              {TAB_LABEL[t]}
              {tab === t && <span className="grad-fill absolute inset-x-3 -bottom-px h-0.5 rounded-full" />}
            </button>
          ))}
        </div>
        {r?.status === 'failed' || r?.status === 'cancelled' ? (
          <Failure message={r.error?.message ?? 'This run stopped before results were produced.'} detail={r.error?.technical ?? null} />
        ) : (
          <div className="min-h-0 flex-1">
            {tab === 'obligations' && <ObligationsTab runId={id} oid={oid} />}
            {tab === 'comparisons' && <ComparisonsTab runId={id} />}
            {tab === 'changes' && <ChangesTab runId={id} />}
            {tab === 'gaps' && <GapsTab runId={id} />}
            {tab === 'audit' && <AuditTab runId={id} />}
          </div>
        )}
      </div>
    </Scene>
  );
}
