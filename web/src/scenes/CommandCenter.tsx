import clsx from 'clsx';
import { motion } from 'framer-motion';
import { ArrowUpRight, Plus, Radio } from 'lucide-react';
import { useEffect, type ReactNode } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import { useMetrics, useTrend } from '@/api/studio';
import type { Metrics } from '@/api/types';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { stagger } from '@/lib/motion';
import { Scene } from '@/shell/Shell';
import { useSpace } from '@/three/SpaceContext';
import { Donut, Histogram, RouteStrip, Sparkline, Trend, Waterfall } from '@/ui/charts';
import { Btn, Chip, Empty, Failure, Glass, Label, Metric, NOT_REPORTED, pct, Rise, Roll, Skel, Tip } from '@/ui/kit';

const RUN_STATE: Record<string, 'ok' | 'bad' | 'live' | 'idle'> = { succeeded: 'ok', failed: 'bad', cancelled: 'idle', queued: 'idle', starting: 'live', running: 'live' };

function rate(n: number | null | undefined, d: number | null | undefined): number | null {
  return n === null || n === undefined || !d ? null : n / d;
}

function Tile({ children, onClick, className, label }: { children: ReactNode; onClick?: () => void; className?: string; label: string }) {
  return (
    <Rise className={clsx('min-h-0', className)}>
      <button type="button" onClick={onClick} aria-label={label} className="solid flex h-full w-full flex-col items-stretch gap-2 p-4 text-left [&>*]:w-full transition-[transform,box-shadow] duration-300 ease-studio hover:-translate-y-0.5 hover:shadow-lift">
        {children}
      </button>
    </Rise>
  );
}

const PAIR_LABEL: Record<string, string> = { circular_vs_policy: 'circular_vs_policy', circular_vs_rule: 'circular_vs_rule', policy_vs_rule: 'policy_vs_rule' };

function PairRow({ k, p }: { k: string; p: Metrics['comparisons'][string] }) {
  const state = p.compared === 0 ? 'not' : p.differences > 0 ? 'diff' : p.not_compared > 0 ? 'part' : 'clean';
  const why = Object.entries(p.statuses).filter(([s]) => s !== 'compared').map(([s, n]) => `${s}×${n}`).join(', ');
  return (
    <div className="flex items-center justify-between gap-2 text-xs">
      <span className="mono truncate text-ink-2">{PAIR_LABEL[k]}</span>
      {state === 'not' ? (
        <Chip s="idle" dashed mono tip={why}>not_compared</Chip>
      ) : state === 'diff' ? (
        <Chip s="bad" mono tip={`${p.compared} compared${why ? `; ${why}` : ''}`}>{p.differences} diff</Chip>
      ) : (
        <Chip s="ok" mono tip={why || `${p.compared} compared`}>{state === 'part' ? `[] · ${p.not_compared} n/c` : '[]'}</Chip>
      )}
    </div>
  );
}

export default function CommandCenter() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const runs = useRuns({ page_size: 100 }, true);
  const items = runs.data?.items ?? [];
  const runId = sp.get('run') ?? items.find((r) => r.status === 'succeeded')?.run_id ?? items[0]?.run_id;
  const listed = items.find((r) => r.run_id === runId);
  const m0 = useMetrics(runId, false);
  const run = listed ?? (m0.data ? { status: m0.data.status, display_name: m0.data.display_name, created_at: m0.data.created_at, check_id: m0.data.trace_id ?? runId ?? '' } : undefined);
  const live = !!run && ['queued', 'starting', 'running'].includes(run.status);
  const m = useMetrics(runId, live);
  const trend = useTrend();
  const space = useSpace();
  useEffect(() => {
    space.set({ energy: live ? 0.6 : 0, mode: 'none' });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live]);

  // With ?run= the hero renders from /metrics alone (it carries name, status, date): no list waterfall.
  if (runs.isLoading && !sp.get('run')) return <Scene><Skel className="h-full" /></Scene>;
  if (runs.isError) return <Scene><Failure message={runs.error.message} onRetry={() => void runs.refetch()} /></Scene>;
  if (!runs.isLoading && !items.length) {
    return (
      <Scene className="items-center justify-center">
        <Glass className="max-w-lg p-10 text-center">
          <div className="label mb-3">Command Center</div>
          <h1 className="text-2xl">No analyses yet</h1>
          <p className="mt-2 text-ink-2">Every number here comes from a real run. Start one to fill the dashboard.</p>
          <Btn kind="grad" icon={Plus} className="mt-6" onClick={() => nav('/new')}>New analysis</Btn>
        </Glass>
      </Scene>
    );
  }
  const d = m.data;
  const go = (to: string) => runId && nav(to.replace(':id', runId));
  const t = trend.data ?? [];

  return (
    <Scene>
      <motion.div variants={stagger} initial="initial" animate="animate" className="grid h-full min-h-0 grid-cols-12 grid-rows-[auto_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.5fr)] gap-3">
        {/* Hero strip */}
        <Rise className="col-span-12">
          <Glass className="flex items-center gap-8 px-7 py-5">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <Chip s={RUN_STATE[run?.status ?? 'queued'] ?? 'idle'} mono>{run?.status}</Chip>
                {d?.circular_no && <span className="mono text-xs text-ink-2">{d.circular_no}</span>}
                {d?.document_id && <span className="mono truncate text-xs text-ink-3">{d.document_id}</span>}
              </div>
              <h1 className="mt-2 truncate text-2xl" title={run?.display_name}>{run?.display_name}</h1>
              <div className="mono mt-1 flex flex-wrap gap-x-4 text-xs text-ink-2">
                <span>trace_id={d?.trace_id ?? run?.check_id}</span>
                <span>run_id={runId}</span>
                <span>{fmtDateTime(run?.created_at)}</span>
                <span>duration={d?.duration_s != null ? fmtDuration(d.duration_s) : live ? 'running' : '—'}</span>
              </div>
            </div>
            {live && (
              <Btn kind="grad" icon={Radio} onClick={() => go('/runs/:id/live')}>Open live pipeline</Btn>
            )}
            <button type="button" onClick={() => go('/runs/:id?tab=obligations')} className="group text-right" title="Open the run">
              <Label>Obligations extracted</Label>
              <div className="mono grad-text text-3xl font-light leading-none">{d?.obligations != null ? <Roll value={d.obligations} /> : '—'}</div>
              {d && d.obligations == null && <div className="text-xs italic text-ink-3">{live ? 'run in progress' : NOT_REPORTED}</div>}
            </button>
            <div className="hidden shrink-0 xl:block">
              <Label className="mb-1">Last {Math.min(t.length, 12)} runs</Label>
              <Sparkline values={t.slice(-12).map((p) => p.obligations)} labels={t.slice(-12).map((p) => `${p.display_name.slice(0, 22)} · ${fmtDateTime(p.created_at)}`)} />
            </div>
          </Glass>
        </Rise>

        {m.isError && <div className="col-span-12"><Failure message={m.error.message} onRetry={() => void m.refetch()} /></div>}

        {/* KPI row 1 */}
        <Tile className="col-span-2" label="Obligation status" onClick={() => go('/runs/:id?tab=obligations')}>
          <Label>Status</Label>
          {d?.obligations != null ? (
            <div className="mono grid grid-cols-3 gap-1 text-xs">
              {([['VERIFIED', d.verified, 'text-ok-ink'], ['DISPUTED', d.disputed, 'text-warn-ink'], ['QUARANT.', d.quarantined, 'text-bad-ink']] as const).map(([k, v, c]) => (
                <div key={k}>
                  <div className={clsx('text-xl font-light', c)}><Roll value={v} /></div>
                  <div className="text-[10px] text-ink-2">{k}</div>
                  <div className="text-[10px] text-ink-3">{d.obligations ? pct((v ?? 0) / d.obligations) : '—'}</div>
                </div>
              ))}
            </div>
          ) : <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div>}
        </Tile>
        <Rise className="col-span-2"><Metric label="a1–a2 agreement" value={d?.a1_a2_agreement_rate} format={pct} sub={d?.obligations_compared != null ? `${d.obligations_compared} obligations compared · C3` : undefined} onClick={() => go('/runs/:id?tab=obligations')} tip="maker_checker_deltas.obligation_agreement_rate" /></Rise>
        <Rise className="col-span-2"><Metric label="C1 grounding pass" value={rate(d?.c1_grounded, d?.c1_total)} format={pct} sub={d?.c1_total ? `${d.c1_grounded}/${d.c1_total} quotes grounded` : undefined} onClick={() => go('/runs/:id?tab=obligations')} tip="C1 quote_grounding outcomes from the C6 audit log" /></Rise>
        <Rise className="col-span-2"><Metric label="C2 double-read agree" value={rate(d?.c2_agree, d?.c2_total)} format={pct} sub={d?.c2_total ? `${d.c2_agree}/${d.c2_total} · ${d.c2_no_threshold} no threshold` : undefined} onClick={() => go('/runs/:id?tab=obligations')} tip="C2 number_double_read outcomes" /></Rise>
        <Rise className="col-span-2"><Metric label="Gap flags · C3_coverage" value={d?.coverage_flags} sub={d?.coverage_total_clauses != null ? `of ${d.coverage_total_clauses} clauses` : undefined} onClick={() => go('/runs/:id?tab=gaps')} tip="coverage_report.flagged_clauses + partial_flagged_clauses" /></Rise>
        <Tile className="col-span-2" label="Integrity" onClick={() => go('/runs/:id?tab=audit')}>
          <Label>C6 audit · independence</Label>
          {d?.audit_verified == null ? <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div> : (
            <div className="space-y-1.5 text-xs">
              <Chip s={d.audit_verified ? 'ok' : 'bad'} mono>{d.audit_verified ? `chain verified · ${d.audit_events}` : 'chain broken'}</Chip>
              {([['a1_a2_same_family', d.a1_a2_same_family], ['a3_a4_same_family', d.a3_a4_same_family]] as const).map(([k, v]) => (
                <div key={k} className="mono flex items-center justify-between gap-2">
                  <span className="truncate text-ink-2">{k}</span>
                  <Chip s={v ? 'warn' : 'ok'} mono tip={v ? (d.independence_note ?? 'same model family: agreement is weaker evidence') : 'independent families'}>{String(v)}</Chip>
                </div>
              ))}
            </div>
          )}
        </Tile>

        {/* KPI row 2 */}
        <Tile className="col-span-3" label="Comparisons" onClick={() => go('/runs/:id?tab=comparisons')}>
          <div className="flex items-center justify-between"><Label>Comparisons · C5</Label>{d?.drift_count != null && <span className="mono text-xs text-ink-2">drift={d.drift_count}</span>}</div>
          {d && Object.keys(d.comparisons).length ? <div className="space-y-1.5">{Object.entries(d.comparisons).map(([k, p]) => <PairRow key={k} k={k} p={p} />)}</div> : <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div>}
        </Tile>
        <Tile className="col-span-3" label="Change intents" onClick={() => go('/runs/:id?tab=changes')}>
          <Label>Change intents · mid</Label>
          {d && Object.keys(d.change_intents_by_type).length ? (
            <div className="mono grid grid-cols-2 gap-x-6 text-xs">
              <div className="space-y-1">
                <div className="text-[10px] uppercase tracking-[0.08em] text-ink-3">gap_type</div>
                {Object.entries(d.change_intents_by_type).map(([k, v]) => <div key={k} className="flex justify-between gap-2"><span className="truncate text-ink-2">{k}</span><span>{v}</span></div>)}
              </div>
              <div className="space-y-1">
                <div className="text-[10px] uppercase tracking-[0.08em] text-ink-3">decision</div>
                {Object.entries(d.change_intents_by_state).map(([k, v]) => <div key={k} className="flex justify-between gap-2"><span className={k === 'pending' ? 'text-warn-ink' : k === 'approved' ? 'text-ok-ink' : 'text-ink-2'}>{k}</span><span>{v}</span></div>)}
              </div>
            </div>
          ) : <div className="text-sm italic text-ink-3">{d?.status === 'succeeded' ? 'no change intents in this run' : NOT_REPORTED}</div>}
        </Tile>
        <Rise className="col-span-2"><Metric label="OCR pages" value={d?.ocr_pages} sub={d?.pages_total != null ? `of ${d.pages_total} · mean conf ${d.mean_ocr_confidence != null ? d.mean_ocr_confidence.toFixed(4) : '—'}` : undefined} onClick={() => go('/runs/:id/pages/1')} tip="document_record.ocr_page_count; mean of ocr_region_check.mean_confidence" /></Rise>
        <Tile className="col-span-2" label="Timing" onClick={() => go('/runs/:id/live')}>
          <Label>Ingest vs LLM</Label>
          {d?.ingestion_s == null && d?.llm_s == null ? <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div> : (
            <div className="mono space-y-0.5 text-xs">
              <div className="flex justify-between"><span className="text-ink-2">startup</span><span>{d?.startup_s?.toFixed(1) ?? '—'}s</span></div>
              <div className="flex justify-between"><span className="text-ink-2">track_a</span><span>{d?.ingestion_s?.toFixed(1) ?? '—'}s</span></div>
              <div className="flex justify-between"><span className="text-ink-2">layers_3–6</span><span>{d?.llm_s?.toFixed(1) ?? '—'}s</span></div>
            </div>
          )}
        </Tile>
        <Tile className="col-span-2" label="External calls" onClick={() => go('/runs/:id/live')}>
          <Label>Calls · cache · retries</Label>
          {d?.calls_total == null ? <div className="text-sm italic text-ink-3">{live ? 'reported at run end' : NOT_REPORTED}</div> : (
            <div className="mono space-y-0.5 text-xs">
              <div className="flex justify-between"><span className="text-ink-2">live/total</span><span>{d.calls_live}/{d.calls_total}</span></div>
              <div className="flex justify-between"><span className="text-ink-2">cache_hit</span><span>{d.cache_hit_rate != null ? pct(d.cache_hit_rate) : '—'}</span></div>
              <Tip content={<div className="mono text-xs">{d.aliases.map((a) => <div key={a.alias}>{a.alias}: {a.calls} calls, 429×{a.http_429_retries}, fallback×{a.fallbacks}</div>)}</div>}>
                <div tabIndex={0} className="flex justify-between"><span className="text-ink-2">429/fallback</span><span>{d.retries_total}/{d.fallbacks_total}</span></div>
              </Tip>
            </div>
          )}
        </Tile>

        {/* Charts */}
        <Rise className="col-span-3 min-h-0"><div className="solid flex h-full flex-col p-4"><Label className="mb-2">Stage timing waterfall</Label><div className="min-h-0 flex-1"><Waterfall spans={d?.stages ?? []} total={d?.duration_s ?? null} /></div></div></Rise>
        <Rise className="col-span-2 min-h-0"><div className="solid flex h-full flex-col p-4"><Label className="mb-2">Obligation status</Label><div className="flex min-h-0 flex-1 items-center">
          {d?.obligations != null ? <Donut size={96} parts={[{ label: 'VERIFIED', value: d.verified ?? 0, color: '#10B981' }, { label: 'DISPUTED', value: d.disputed ?? 0, color: '#F59E0B' }, { label: 'QUARANTINED', value: d.quarantined ?? 0, color: '#EF4444' }]} /> : <span className="text-sm italic text-ink-3">{NOT_REPORTED}</span>}
        </div></div></Rise>
        <Rise className="col-span-2 min-h-0"><div className="solid flex h-full flex-col p-4"><Label className="mb-2">OCR confidence</Label><div className="min-h-0 flex-1"><Histogram values={d?.ocr_confidences ?? []} /></div></div></Rise>
        <Rise className="col-span-2 min-h-0"><div className="solid flex h-full flex-col p-4"><Label className="mb-2">Route per page</Label><div className="min-h-0 flex-1"><RouteStrip routes={d?.page_routes ?? []} onPick={(p) => go(`/runs/:id/pages/${p}`)} /></div></div></Rise>
        <Rise className="col-span-3 min-h-0"><div className="solid flex h-full flex-col p-4">
          <div className="mb-2 flex items-center justify-between"><Label>Trend across runs</Label><Tip content="Open the selected run"><button type="button" onClick={() => go('/runs/:id')} className="text-ink-2 hover:text-ink" aria-label="Open run"><ArrowUpRight className="h-4 w-4" strokeWidth={1.5} /></button></Tip></div>
          <div className="min-h-0 flex-1">{trend.data ? <Trend points={t.map((p) => ({ label: `${p.display_name.slice(0, 18)} ${fmtDateTime(p.created_at)}`, obligations: p.obligations, verified: p.verified }))} /> : <Skel className="h-full" />}</div>
        </div></Rise>
        {!d && m.isLoading && <div className="col-span-12"><Empty title="Loading run metrics…" /></div>}
      </motion.div>
    </Scene>
  );
}
