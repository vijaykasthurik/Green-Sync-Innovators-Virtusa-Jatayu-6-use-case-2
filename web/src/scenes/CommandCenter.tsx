import clsx from 'clsx';
import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from 'framer-motion';
import { ArrowUpRight, Plus, Radio } from 'lucide-react';
import { forwardRef, useCallback, useRef, useState, type ReactNode } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import { useAuth } from '@/auth/AuthContext';
import { useMetrics, useTrend } from '@/api/studio';
import type { Metrics } from '@/api/types';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { EASE } from '@/lib/motion';
import { Scene } from '@/shell/Shell';
import { PALETTE } from '@/theme/palette';
import { Donut, Histogram, RouteStrip, Sparkline, Trend, Waterfall } from '@/ui/charts';
import { Btn, Chip, Empty, Failure, Glass, Loading, NOT_REPORTED, pct, Roll, Skel, Tip, useWait } from '@/ui/kit';
import { AnalystWork } from './AnalystWork';
import { ExpandedTileDialog, type TileId } from './CommandCenterDetail';

const RUN_STATE: Record<string, 'ok' | 'bad' | 'live' | 'idle'> = {
  succeeded: 'ok',
  failed: 'bad',
  cancelled: 'idle',
  queued: 'idle',
  starting: 'live',
  running: 'live',
};

function rate(n: number | null | undefined, d: number | null | undefined): number | null {
  return n === null || n === undefined || !d ? null : n / d;
}

/** Insert zero-width break opportunities after underscores so long technical keys wrap cleanly at `_`. */
function wrapKey(key: string): ReactNode {
  const parts = key.split('_');
  return parts.map((p, i) => (
    <span key={i}>
      {i > 0 && '_'}
      {i > 0 && <wbr />}
      {p}
    </span>
  ));
}

function TileHeader({ title, right }: { title: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="truncate text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">{title}</span>
      <span className="flex shrink-0 items-center gap-1.5">
        {right}
        <ArrowUpRight className="h-3.5 w-3.5 text-ink-3 opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-visible:opacity-100" strokeWidth={1.75} aria-hidden />
      </span>
    </div>
  );
}

const KpiButton = forwardRef<
  HTMLButtonElement,
  {
    id: TileId;
    span: 'span-1' | 'span-2' | 'span-3' | 'span-4';
    chart?: boolean;
    label: string;
    onOpen: (id: TileId) => void;
    tileRef: (el: HTMLElement | null) => void;
    children: ReactNode;
  }
>(function KpiButton({ id, span, chart, label, onOpen, tileRef, children }, ref) {
  const reduce = useReducedMotion();
  return (
    <motion.button
      ref={(el) => {
        tileRef(el);
        if (typeof ref === 'function') ref(el);
        else if (ref) ref.current = el;
      }}
      type="button"
      layoutId={reduce ? undefined : `tile-${id}`}
      onClick={() => onOpen(id)}
      aria-label={label}
      transition={{ duration: reduce ? 0.001 : 0.4, ease: EASE }}
      className={clsx(
        'solid tile group flex h-full w-full cursor-pointer flex-col justify-between text-left [&>*]:w-full transition-[transform,box-shadow] duration-200 ease-studio hover:-translate-y-0.5 hover:shadow-lift',
        chart && 'chart',
        span,
      )}
    >
      {children}
    </motion.button>
  );
});

function StatTile({
  id,
  span = 'span-1',
  label,
  value,
  format,
  sub,
  tip,
  onOpen,
  tileRef,
}: {
  id: TileId;
  span?: 'span-1' | 'span-2';
  label: string;
  value: number | null | undefined;
  format?: (n: number) => string;
  sub?: ReactNode;
  tip?: string;
  onOpen: (id: TileId) => void;
  tileRef: (el: HTMLElement | null) => void;
}) {
  const body = (
    <KpiButton id={id} span={span} label={label} onOpen={onOpen} tileRef={tileRef}>
      <TileHeader title={label} />
      {value === null || value === undefined ? (
        <div className="text-xs italic text-ink-3">{NOT_REPORTED}</div>
      ) : (
        <div className="mono text-[30px] font-light leading-none text-ink">
          <Roll value={value} format={format} />
        </div>
      )}
      <div className="truncate text-[12px] text-ink-3">{sub ?? '\u00a0'}</div>
    </KpiButton>
  );
  return tip ? <Tip content={tip}>{body}</Tip> : body;
}

const PAIR_LABEL: Record<string, string> = {
  circular_vs_policy: 'circular_vs_policy',
  circular_vs_rule: 'circular_vs_rule',
  policy_vs_rule: 'policy_vs_rule',
};

function PairRow({ k, p }: { k: string; p: Metrics['comparisons'][string] }) {
  const state = p.compared === 0 ? 'not' : p.differences > 0 ? 'diff' : p.not_compared > 0 ? 'part' : 'clean';
  const why = Object.entries(p.statuses).filter(([s]) => s !== 'compared').map(([s, n]) => `${s}×${n}`).join(', ');
  return (
    <div className="flex min-h-[24px] items-center justify-between gap-2 text-[12px]">
      <span className="mono break-words text-ink-2">{wrapKey(PAIR_LABEL[k] ?? k)}</span>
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
  const { can } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const reduce = useReducedMotion();
  const runs = useRuns({ page_size: 100 }, true);
  const items = runs.data?.items ?? [];
  const runId = sp.get('run') ?? items.find((r) => r.status === 'succeeded')?.run_id ?? items[0]?.run_id;
  const listed = items.find((r) => r.run_id === runId);
  const m0 = useMetrics(runId, false);
  const run = listed ?? (m0.data ? { status: m0.data.status, display_name: m0.data.display_name, created_at: m0.data.created_at, check_id: m0.data.trace_id ?? runId ?? '' } : undefined);
  const live = !!run && ['queued', 'starting', 'running'].includes(run.status);
  const m = useMetrics(runId, live);
  const trend = useTrend();

  const [expandedId, setExpandedId] = useState<TileId | null>(null);
  const tileRefs = useRef<Partial<Record<TileId, HTMLElement | null>>>({});

  const openTile = useCallback((id: TileId) => setExpandedId(id), []);
  const closeTile = useCallback(() => {
    const id = expandedId;
    setExpandedId(null);
    if (id) {
      requestAnimationFrame(() => tileRefs.current[id]?.focus({ preventScroll: true }));
    }
  }, [expandedId]);

  const wait = useWait(runs.isLoading && !sp.get('run'));
  if (wait) return <Scene><Loading wait={wait} label="Loading runs" size="page" /></Scene>;
  if (runs.isError) return <Scene><Failure message={runs.error.message} onRetry={() => void runs.refetch()} /></Scene>;
  if (!runs.isLoading && !items.length) {
    return (
      <Scene className="flex min-h-[calc(100vh-72px)] items-center justify-center">
        <Glass className="max-w-lg p-10 text-center">
          <div className="label mb-3">Command Center</div>
          <h1 className="text-2xl">No analyses yet</h1>
          <p className="mt-2 text-ink-2">Every number here comes from a real run.</p>
          {can('start_run') && <Btn kind="primary" icon={Plus} className="mt-6" onClick={() => nav('/new')}>New analysis</Btn>}
        </Glass>
      </Scene>
    );
  }
  const d = m.data;
  const go = (to: string) => runId && nav(to.replace(':id', runId));
  const t = trend.data ?? [];
  // Home puts the person's own work first. A chosen run is shown on its own.
  const home = !sp.get('run');
  const RunName = home ? 'h2' : 'h1';

  return (
    <LayoutGroup>
      {home && (
        <Scene className="!pb-0">
          <AnalystWork />
          <h2 className="mx-auto max-w-[1160px] px-2 font-sans text-lg font-medium text-ink sm:px-6">The newest finished check, measured</h2>
        </Scene>
      )}
      <div className={home ? 'w-full' : 'w-full pt-6'}>
        <div className="kpi-grid">
          {/* Row 1: Run header (span-3) + Obligations extracted (span-1) */}
          <motion.div
            ref={(el) => { tileRefs.current.header = el; }}
            layoutId={reduce ? undefined : 'tile-header'}
            role="button"
            tabIndex={0}
            aria-label="Run overview"
            onClick={() => openTile('header')}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                openTile('header');
              }
            }}
            transition={{ duration: reduce ? 0.001 : 0.4, ease: EASE }}
            className="solid tile span-3 group flex cursor-pointer flex-col justify-between transition-[transform,box-shadow] duration-200 ease-studio hover:-translate-y-0.5 hover:shadow-lift"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Chip s={RUN_STATE[run?.status ?? 'queued'] ?? 'idle'} mono>{run?.status}</Chip>
              {d?.circular_no && <span className="mono text-xs text-ink-2">{d.circular_no}</span>}
              {d?.document_id && <span className="mono truncate text-xs text-ink-3">{d.document_id}</span>}
              <span className="ml-auto flex items-center gap-2">
                {live && (
                  <Btn
                    size="sm"
                    kind="primary"
                    icon={Radio}
                    onClick={(e) => {
                      e.stopPropagation();
                      go('/runs/:id/live');
                    }}
                  >
                    Open live pipeline
                  </Btn>
                )}
                <ArrowUpRight className="h-3.5 w-3.5 text-ink-3 opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-visible:opacity-100" strokeWidth={1.75} aria-hidden />
              </span>
            </div>
            <RunName className="mt-2 truncate text-[28px] font-light leading-tight tracking-[-0.02em] text-ink" title={run?.display_name}>
              {run?.display_name}
            </RunName>
            <div className="mono mt-2 flex flex-wrap gap-x-4 gap-y-0.5 text-[12px] text-ink-2">
              <span>trace_id={d?.trace_id ?? run?.check_id}</span>
              <span>run_id={runId}</span>
              <span>{fmtDateTime(run?.created_at)}</span>
              <span>duration={d?.duration_s != null ? fmtDuration(d.duration_s) : live ? 'running' : '—'}</span>
            </div>
          </motion.div>

          <KpiButton id="obligations" span="span-1" label="Obligations extracted" onOpen={openTile} tileRef={(el) => { tileRefs.current.obligations = el; }}>
            <TileHeader title="Obligations extracted" />
            <div className="flex items-center justify-between gap-2">
              <div className="mono text-ink text-[44px] font-light leading-none">
                {d?.obligations != null ? <Roll value={d.obligations} /> : '—'}
              </div>
              <div className="min-w-0 shrink-0">
                <Sparkline w={110} h={42} values={t.slice(-6).map((p) => p.obligations)} labels={t.slice(-6).map((p) => `${p.display_name.slice(0, 20)} · ${fmtDateTime(p.created_at)}`)} />
              </div>
            </div>
            <div className="truncate text-[12px] text-ink-3">Last {Math.min(t.length, 6)} runs</div>
          </KpiButton>

          {m.isError && <div className="span-4"><Failure message={m.error.message} onRetry={() => void m.refetch()} /></div>}

          {/* Row 2: Status (1) · A1–A2 agreement (1) · C1 grounding pass (1) · C2 double-read agree (1) */}
          <KpiButton id="status" span="span-1" label="Obligation status" onOpen={openTile} tileRef={(el) => { tileRefs.current.status = el; }}>
            <TileHeader title="Status" />
            {d?.obligations != null ? (
              <div className="mono grid grid-cols-3 gap-2">
                {([['VERIFIED', d.verified, 'text-ok-ink'], ['DISPUTED', d.disputed, 'text-warn-ink'], ['QUARANT.', d.quarantined, 'text-bad-ink']] as const).map(([k, v, c]) => (
                  <div key={k} className="min-w-0">
                    <div className={clsx('text-[24px] font-light leading-none', c)}><Roll value={v} /></div>
                    <div className="mt-1 truncate text-[10px] text-ink-2">{k}</div>
                    <div className="text-[11px] text-ink-3">{d.obligations ? pct((v ?? 0) / d.obligations) : '—'}</div>
                  </div>
                ))}
              </div>
            ) : <div className="text-xs italic text-ink-3">{NOT_REPORTED}</div>}
          </KpiButton>

          <StatTile id="a1_a2" label="a1–a2 agreement" value={d?.a1_a2_agreement_rate} format={pct} sub={d?.obligations_compared != null ? `${d.obligations_compared} obligations compared · C3` : undefined} tip="maker_checker_deltas.obligation_agreement_rate" onOpen={openTile} tileRef={(el) => { tileRefs.current.a1_a2 = el; }} />

          <StatTile id="c1" label="C1 grounding pass" value={rate(d?.c1_grounded, d?.c1_total)} format={pct} sub={d?.c1_total ? `${d.c1_grounded}/${d.c1_total} quotes grounded` : undefined} tip="C1 quote_grounding outcomes from the C6 audit log" onOpen={openTile} tileRef={(el) => { tileRefs.current.c1 = el; }} />

          <StatTile id="c2" label="C2 double-read agree" value={rate(d?.c2_agree, d?.c2_total)} format={pct} sub={d?.c2_total ? `${d.c2_agree}/${d.c2_total} · ${d.c2_no_threshold} no threshold` : undefined} tip="C2 number_double_read outcomes" onOpen={openTile} tileRef={(el) => { tileRefs.current.c2 = el; }} />

          {/* Row 3: Gap flags (1) · C6 audit & independence (1) · OCR pages (1) · Calls · cache · retries (1) */}
          <StatTile id="gaps" label="Gap flags · C3_coverage" value={d?.coverage_flags} sub={d?.coverage_total_clauses != null ? `of ${d.coverage_total_clauses} clauses` : undefined} tip="coverage_report.flagged_clauses + partial_flagged_clauses" onOpen={openTile} tileRef={(el) => { tileRefs.current.gaps = el; }} />

          <KpiButton id="c6" span="span-1" label="Integrity" onOpen={openTile} tileRef={(el) => { tileRefs.current.c6 = el; }}>
            <TileHeader title="C6 audit · independence" />
            {d?.audit_verified == null ? <div className="text-xs italic text-ink-3">{NOT_REPORTED}</div> : (
              <div className="space-y-1.5 text-[11px]">
                <div>
                  <Chip s={d.audit_verified ? 'ok' : 'bad'} mono>{d.audit_verified ? `verified · ${d.audit_events}` : 'chain broken'}</Chip>
                </div>
                {([['a1_a2_same_family', d.a1_a2_same_family], ['a3_a4_same_family', d.a3_a4_same_family]] as const).map(([k, v]) => (
                  <div key={k} className="mono flex items-center justify-between gap-1.5">
                    <span className="break-words text-ink-2">{wrapKey(k)}</span>
                    <Chip s={v ? 'warn' : 'ok'} mono>{String(v)}</Chip>
                  </div>
                ))}
              </div>
            )}
          </KpiButton>

          <StatTile id="ocr_pages" label="OCR pages" value={d?.ocr_pages} sub={d?.pages_total != null ? `of ${d.pages_total} · mean conf ${d.mean_ocr_confidence != null ? d.mean_ocr_confidence.toFixed(4) : '—'}` : undefined} tip="document_record.ocr_page_count; mean of ocr_region_check.mean_confidence" onOpen={openTile} tileRef={(el) => { tileRefs.current.ocr_pages = el; }} />

          <KpiButton id="calls" span="span-1" label="External calls" onOpen={openTile} tileRef={(el) => { tileRefs.current.calls = el; }}>
            <TileHeader title="Calls · cache · retries" />
            {d?.calls_total == null ? <div className="text-xs italic text-ink-3">{live ? 'reported at run end' : NOT_REPORTED}</div> : (
              <div className="mono divide-y divide-hair text-[12px]">
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">live/total</span><span className="shrink-0 whitespace-nowrap text-ink">{d.calls_live}/{d.calls_total}</span></div>
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">cache_hit</span><span className="shrink-0 whitespace-nowrap text-ink">{d.cache_hit_rate != null ? pct(d.cache_hit_rate) : '—'}</span></div>
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">429/fallback</span><span className="shrink-0 whitespace-nowrap text-ink">{d.retries_total}/{d.fallbacks_total}</span></div>
              </div>
            )}
          </KpiButton>

          {/* Row 4: Comparisons · C5 (2) · Change intents · mid (1) · Ingest vs LLM (1) */}
          <KpiButton id="comparisons" span="span-2" label="Comparisons" onOpen={openTile} tileRef={(el) => { tileRefs.current.comparisons = el; }}>
            <TileHeader title="Comparisons · C5" right={d?.drift_count != null && <span className="mono text-[11px] text-ink-2">drift={d.drift_count}</span>} />
            {d && Object.keys(d.comparisons).length ? (
              <div className="space-y-1">
                {Object.entries(d.comparisons).map(([k, p]) => <PairRow key={k} k={k} p={p} />)}
              </div>
            ) : <div className="text-xs italic text-ink-3">{NOT_REPORTED}</div>}
          </KpiButton>

          <KpiButton id="changes" span="span-1" label="Change intents" onOpen={openTile} tileRef={(el) => { tileRefs.current.changes = el; }}>
            <TileHeader title="Change intents · mid" />
            {d && Object.keys(d.change_intents_by_type).length ? (
              <div className="mono grid grid-cols-2 gap-x-3 text-[11px]">
                <div className="space-y-0.5">
                  <div className="text-[10px] uppercase tracking-[0.08em] text-ink-3">gap_type</div>
                  {Object.entries(d.change_intents_by_type).map(([k, v]) => (
                    <div key={k} className="flex min-h-[24px] items-center justify-between gap-1">
                      <span className="break-words text-ink-2">{wrapKey(k)}</span>
                      <span className="shrink-0 text-ink">{v}</span>
                    </div>
                  ))}
                </div>
                <div className="space-y-0.5">
                  <div className="text-[10px] uppercase tracking-[0.08em] text-ink-3">decision</div>
                  {Object.entries(d.change_intents_by_state).map(([k, v]) => (
                    <div key={k} className="flex min-h-[24px] items-center justify-between gap-1">
                      <span className={k === 'pending' ? 'text-warn-ink' : k === 'approved' ? 'text-ok-ink' : 'text-ink-2'}>{k}</span>
                      <span className="shrink-0 text-ink">{v}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : <div className="text-xs italic text-ink-3">{d?.status === 'succeeded' ? 'no change intents' : NOT_REPORTED}</div>}
          </KpiButton>

          <KpiButton id="timing" span="span-1" label="Timing" onOpen={openTile} tileRef={(el) => { tileRefs.current.timing = el; }}>
            <TileHeader title="Ingest vs LLM" />
            {d?.ingestion_s == null && d?.llm_s == null ? <div className="text-xs italic text-ink-3">{NOT_REPORTED}</div> : (
              <div className="mono divide-y divide-hair text-[12px]">
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">startup</span><span className="shrink-0 whitespace-nowrap text-ink">{d?.startup_s?.toFixed(1) ?? '—'}s</span></div>
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">track_a</span><span className="shrink-0 whitespace-nowrap text-ink">{d?.ingestion_s?.toFixed(1) ?? '—'}s</span></div>
                <div className="flex min-h-[24px] items-center justify-between gap-2"><span className="text-ink-2">layers_3–6</span><span className="shrink-0 whitespace-nowrap text-ink">{d?.llm_s?.toFixed(1) ?? '—'}s</span></div>
              </div>
            )}
          </KpiButton>

          {/* Row 5: Stage timing waterfall (2) · Obligation status donut (1) · Route per page (1) */}
          <KpiButton id="waterfall" span="span-2" chart label="Stage timing waterfall" onOpen={openTile} tileRef={(el) => { tileRefs.current.waterfall = el; }}>
            <TileHeader title="Stage timing waterfall" />
            <div className="min-h-0 flex-1 pt-2 pb-1"><Waterfall spans={d?.stages ?? []} total={d?.duration_s ?? null} /></div>
          </KpiButton>

          <KpiButton id="donut" span="span-1" chart label="Obligation status chart" onOpen={openTile} tileRef={(el) => { tileRefs.current.donut = el; }}>
            <TileHeader title="Obligation status" />
            <div className="flex min-h-0 flex-1 items-center pb-2">
              {d?.obligations != null ? <Donut size={104} parts={[{ label: 'VERIFIED', value: d.verified ?? 0, color: PALETTE.success }, { label: 'DISPUTED', value: d.disputed ?? 0, color: PALETTE.review }, { label: 'QUARANTINED', value: d.quarantined ?? 0, color: PALETTE.danger }]} /> : <span className="text-xs italic text-ink-3">{NOT_REPORTED}</span>}
            </div>
          </KpiButton>

          <KpiButton id="route_strip" span="span-1" chart label="Route per page" onOpen={openTile} tileRef={(el) => { tileRefs.current.route_strip = el; }}>
            <TileHeader title="Route per page" />
            <div className="min-h-0 flex-1 pt-2 pb-2"><RouteStrip routes={d?.page_routes ?? []} interactive={false} /></div>
          </KpiButton>

          {/* Row 6: OCR confidence (1) · Trend across runs (3) */}
          <KpiButton id="ocr_conf" span="span-1" chart label="OCR confidence" onOpen={openTile} tileRef={(el) => { tileRefs.current.ocr_conf = el; }}>
            <TileHeader title="OCR confidence" />
            <div className="flex min-h-0 flex-1 flex-col pt-2 pb-2"><Histogram values={d?.ocr_confidences ?? []} /></div>
          </KpiButton>

          <KpiButton id="trend" span="span-3" chart label="Trend across runs" onOpen={openTile} tileRef={(el) => { tileRefs.current.trend = el; }}>
            <TileHeader title="Trend across runs" />
            <div className="flex min-h-0 flex-1 flex-col pt-2 pb-2">
              {trend.data ? <Trend points={t.map((p) => ({ label: `${p.display_name.slice(0, 18)} ${fmtDateTime(p.created_at)}`, obligations: p.obligations, verified: p.verified }))} /> : <Skel className="h-full" />}
            </div>
          </KpiButton>

          {!d && m.isLoading && <div className="span-4"><Empty title="Loading run metrics…" /></div>}
        </div>
      </div>

      <AnimatePresence>
        {expandedId && runId && (
          <ExpandedTileDialog
            tileId={expandedId}
            runId={runId}
            metrics={d}
            trend={t}
            onClose={closeTile}
            onNavigate={(to) => {
              setExpandedId(null);
              nav(to);
            }}
          />
        )}
      </AnimatePresence>
    </LayoutGroup>
  );
}
