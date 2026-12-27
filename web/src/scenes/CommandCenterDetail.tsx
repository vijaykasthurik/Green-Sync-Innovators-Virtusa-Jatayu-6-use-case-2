import clsx from 'clsx';
import { motion, useReducedMotion } from 'framer-motion';
import { ArrowUpRight, X } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { useAuditS, useChangesS, useGaps, useObligations, usePagesTable } from '@/api/studio';
import type { Metrics, TrendPoint } from '@/api/types';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { EASE } from '@/lib/motion';
import { PALETTE } from '@/theme/palette';
import { Donut, Histogram, RouteStrip, Trend, Waterfall } from '@/ui/charts';
import { Btn, Chip, Label, Mono, NOT_REPORTED, pct, Skel } from '@/ui/kit';

export type TileId =
  | 'header'
  | 'obligations'
  | 'status'
  | 'a1_a2'
  | 'c1'
  | 'c2'
  | 'gaps'
  | 'c6'
  | 'ocr_pages'
  | 'calls'
  | 'comparisons'
  | 'changes'
  | 'timing'
  | 'waterfall'
  | 'donut'
  | 'route_strip'
  | 'ocr_conf'
  | 'trend';

const TILE_TITLES: Record<TileId, string> = {
  header: 'Run overview',
  obligations: 'Obligations extracted',
  status: 'Obligation status breakdown',
  a1_a2: 'A1–A2 agreement',
  c1: 'C1 grounding pass',
  c2: 'C2 double-read agreement',
  gaps: 'Gap flags · C3 coverage',
  c6: 'C6 audit & independence',
  ocr_pages: 'OCR pages',
  calls: 'External calls · cache · retries',
  comparisons: 'Comparisons · C5',
  changes: 'Change intents · mid',
  timing: 'Ingest vs LLM timing',
  waterfall: 'Stage timing waterfall',
  donut: 'Obligation status',
  route_strip: 'Route per page',
  ocr_conf: 'OCR confidence distribution',
  trend: 'Trend across runs',
};

function KV({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="flex min-h-[32px] items-center justify-between gap-4 border-b border-hair py-1.5 text-xs">
      <span className="mono text-ink-2">{k}</span>
      <span className="mono text-right text-ink">{v}</span>
    </div>
  );
}

export function ExpandedTileDialog({
  tileId,
  runId,
  metrics,
  trend,
  onClose,
  onNavigate,
}: {
  tileId: TileId;
  runId: string;
  metrics: Metrics | undefined;
  trend: TrendPoint[];
  onClose: () => void;
  onNavigate: (to: string) => void;
}) {
  const reduce = useReducedMotion();
  const closeRef = useRef<HTMLButtonElement>(null);

  const needObs = ['obligations', 'status', 'a1_a2', 'c1', 'c2'].includes(tileId);
  const needGaps = tileId === 'gaps';
  const needAudit = tileId === 'c6';
  const needPages = ['ocr_pages', 'route_strip', 'ocr_conf'].includes(tileId);
  const needChanges = tileId === 'changes';

  const obs = useObligations(needObs ? runId : undefined, metrics?.status);
  const gaps = useGaps(needGaps ? runId : undefined, metrics?.status);
  const audit = useAuditS(needAudit ? runId : undefined);
  const pages = usePagesTable(needPages ? runId : undefined);
  const changes = useChangesS(needChanges ? runId : undefined, metrics?.status);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [onClose]);

  const d = metrics;

  return createPortal(
    <div
      className="fixed inset-0 z-[95] flex items-center justify-center p-4"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      {/* Backdrop */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: reduce ? 0.001 : 0.2 }}
        onClick={onClose}
        className="fixed inset-0 bg-ink/25"
        aria-hidden
      />

      {/* Shared-element expanded panel */}
      <motion.div
        layoutId={reduce ? undefined : `tile-${tileId}`}
        role="dialog"
        aria-modal="true"
        aria-label={TILE_TITLES[tileId]}
        transition={{ duration: reduce ? 0.001 : 0.4, ease: EASE }}
        className="solid relative z-10 flex h-[min(720px,85vh)] w-[min(1100px,90vw)] flex-col overflow-hidden rounded-[20px] shadow-lift"
      >
        <div className="flex shrink-0 items-center justify-between gap-4 border-b border-hair px-6 py-4">
          <div className="min-w-0">
            <Label>{TILE_TITLES[tileId]}</Label>
            {d?.display_name && <div className="mt-0.5 truncate text-sm text-ink-2">{d.display_name}</div>}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {['obligations', 'status', 'a1_a2', 'c1', 'c2', 'donut'].includes(tileId) && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}?tab=obligations`)}>Open in Review</Btn>
            )}
            {tileId === 'gaps' && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}?tab=gaps`)}>Open Gaps</Btn>
            )}
            {tileId === 'c6' && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}?tab=audit`)}>Open Audit</Btn>
            )}
            {tileId === 'comparisons' && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}?tab=comparisons`)}>Open Comparisons</Btn>
            )}
            {tileId === 'changes' && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}?tab=changes`)}>Open in Review</Btn>
            )}
            {['ocr_pages', 'route_strip', 'ocr_conf'].includes(tileId) && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}/pages/1`)}>Page Inspector</Btn>
            )}
            {['header', 'timing', 'calls', 'waterfall'].includes(tileId) && (
              <Btn size="sm" kind="solid" icon={ArrowUpRight} onClick={() => onNavigate(`/runs/${runId}`)}>Open Run</Btn>
            )}
            <button
              ref={closeRef}
              type="button"
              onClick={onClose}
              aria-label="Close expanded tile"
              className="rounded-chip border border-hair p-2 text-ink-2 hover:bg-mist hover:text-ink"
            >
              <X className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        <div className="scroll-panel min-h-0 flex-1 p-6">
          {tileId === 'header' && d && (
            <div className="space-y-2">
              <KV k="display_name" v={d.display_name} />
              <KV k="status" v={d.status} />
              <KV k="circular_no" v={d.circular_no ?? '—'} />
              <KV k="document_id" v={d.document_id ?? '—'} />
              <KV k="trace_id" v={d.trace_id ?? '—'} />
              <KV k="run_id" v={runId} />
              <KV k="created_at" v={fmtDateTime(d.created_at)} />
              <KV k="duration_s" v={fmtDuration(d.duration_s)} />
              <KV k="pages_total" v={d.pages_total ?? '—'} />
              <KV k="obligations" v={d.obligations ?? '—'} />
            </div>
          )}

          {needObs && (
            <div className="space-y-4">
              {obs.isLoading && <Skel className="h-48" />}
              {obs.data && (
                <table className="w-full text-left text-xs">
                  <thead className="mono border-b border-hair bg-mist text-ink-2">
                    <tr>
                      <th className="px-3 py-2">id</th>
                      <th className="px-3 py-2">clause</th>
                      <th className="px-3 py-2">status</th>
                      <th className="px-3 py-2">C1</th>
                      <th className="px-3 py-2">C2</th>
                      <th className="px-3 py-2">page</th>
                      <th className="px-3 py-2">subject / quote</th>
                    </tr>
                  </thead>
                  <tbody>
                    {obs.data.map((o) => (
                      <tr
                        key={o.id}
                        onClick={() => onNavigate(`/runs/${runId}/obligations/${o.id}`)}
                        className="cursor-pointer border-b border-hair hover:bg-ivory-medium"
                      >
                        <td className="mono px-3 py-2 text-pine">{o.id}</td>
                        <td className="mono px-3 py-2 text-ink-2">{o.clause ?? o.clause_id ?? '—'}</td>
                        <td className="px-3 py-2">
                          <Chip s={o.status === 'VERIFIED' ? 'ok' : o.status === 'DISPUTED' ? 'warn' : 'bad'} mono>{o.status}</Chip>
                        </td>
                        <td className="mono px-3 py-2">{o.c1}</td>
                        <td className="mono px-3 py-2">{o.c2}</td>
                        <td className="mono px-3 py-2">{o.page ?? '—'}</td>
                        <td className="max-w-[380px] truncate px-3 py-2 text-ink">{o.subject ?? o.quote}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {!obs.isLoading && !obs.data && <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div>}
            </div>
          )}

          {tileId === 'gaps' && (
            <div className="space-y-3">
              {gaps.isLoading && <Skel className="h-48" />}
              {gaps.data && (
                <div className="space-y-2">
                  {gaps.data.items.filter((g) => g.status !== 'confirmed').map((g) => (
                    <div key={g.id} className="rounded-card border border-hair p-3">
                      <div className="flex items-center gap-2">
                        <Chip s={g.status === 'set_aside' ? 'bad' : 'warn'} mono>{g.status_label}</Chip>
                        <Mono className="text-xs text-ink-2">{g.clause ?? g.id}</Mono>
                        <Mono className="ml-auto text-xs text-ink-3">p{g.page ?? '—'}</Mono>
                      </div>
                      <p className="mt-1.5 text-sm text-ink">{g.quote || g.title}</p>
                    </div>
                  ))}
                  {gaps.data.items.filter((g) => g.status !== 'confirmed').length === 0 && (
                    <div className="text-sm text-ink-2">No flagged gaps in this run ({gaps.data.items.length} clauses total).</div>
                  )}
                </div>
              )}
            </div>
          )}

          {tileId === 'c6' && (
            <div className="space-y-4">
              {d && (
                <div className="grid grid-cols-2 gap-3">
                  <KV k="audit_verified" v={String(d.audit_verified)} />
                  <KV k="audit_events" v={d.audit_events ?? '—'} />
                  <KV k="a1_a2_same_family" v={String(d.a1_a2_same_family)} />
                  <KV k="a3_a4_same_family" v={String(d.a3_a4_same_family)} />
                </div>
              )}
              {d?.independence_note && <p className="rounded-chip border border-warn-border bg-warn-bg px-3 py-2 text-xs text-warn-ink">{d.independence_note}</p>}
              {audit.isLoading && <Skel className="h-40" />}
              {audit.data && (
                <div className="space-y-1">
                  <Label className="mb-2">Latest audit chain events ({audit.data.event_count})</Label>
                  {audit.data.events.slice(-20).reverse().map((e) => (
                    <div key={e.seq} className="mono grid grid-cols-[50px_90px_1fr_100px] gap-2 border-b border-hair py-1 text-xs">
                      <span className="text-ink-3">#{e.seq}</span>
                      <span className="truncate text-pine">{e.actor}</span>
                      <span className="truncate text-ink">{e.action}</span>
                      <span className="truncate text-right text-ink-3">{e.seal.slice(0, 10)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {needPages && (
            <div className="space-y-5">
              {tileId === 'ocr_conf' && d && (
                <div className="h-[220px]"><Histogram values={d.ocr_confidences ?? []} /></div>
              )}
              {tileId === 'route_strip' && d && (
                <RouteStrip routes={d.page_routes ?? []} onPick={(p) => onNavigate(`/runs/${runId}/pages/${p}`)} />
              )}
              {pages.isLoading && <Skel className="h-40" />}
              {pages.data && (
                <table className="mono w-full text-left text-xs">
                  <thead className="border-b border-hair bg-mist text-ink-2">
                    <tr>
                      <th className="px-3 py-2">page</th>
                      <th className="px-3 py-2">bucket</th>
                      <th className="px-3 py-2">fragments</th>
                      <th className="px-3 py-2">min_conf</th>
                      <th className="px-3 py-2">reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pages.data.rows.map((r) => (
                      <tr key={r.page} onClick={() => onNavigate(`/runs/${runId}/pages/${r.page}`)} className="cursor-pointer border-b border-hair hover:bg-ivory-medium">
                        <td className="px-3 py-2">{r.page}</td>
                        <td className="px-3 py-2">{r.bucket}</td>
                        <td className="px-3 py-2">{r.fragments}</td>
                        <td className="px-3 py-2">{r.min_confidence != null ? r.min_confidence.toFixed(4) : '—'}</td>
                        <td className="px-3 py-2 text-ink-2">{r.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {(tileId === 'calls' || tileId === 'timing' || tileId === 'waterfall') && d && (
            <div className="space-y-6">
              {tileId === 'waterfall' && <div className="h-[260px]"><Waterfall spans={d.stages ?? []} total={d.duration_s ?? null} /></div>}
              {d.stages && d.stages.length > 0 && (
                <div>
                  <Label className="mb-2">Stage timings</Label>
                  <table className="mono w-full text-left text-xs">
                    <thead className="border-b border-hair bg-mist text-ink-2">
                      <tr><th className="px-3 py-2">stage</th><th className="px-3 py-2">start_s</th><th className="px-3 py-2">end_s</th><th className="px-3 py-2">duration</th><th className="px-3 py-2">status</th></tr>
                    </thead>
                    <tbody>
                      {d.stages.map((s) => (
                        <tr key={s.stage} className="border-b border-hair">
                          <td className="px-3 py-2">{s.stage}</td>
                          <td className="px-3 py-2">{s.start_s.toFixed(2)}s</td>
                          <td className="px-3 py-2">{s.end_s != null ? `${s.end_s.toFixed(2)}s` : '—'}</td>
                          <td className="px-3 py-2">{s.end_s != null ? `${(s.end_s - s.start_s).toFixed(2)}s` : '—'}</td>
                          <td className="px-3 py-2">{s.status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {d.aliases && d.aliases.length > 0 && (
                <div>
                  <Label className="mb-2">Model aliases</Label>
                  <table className="mono w-full text-left text-xs">
                    <thead className="border-b border-hair bg-mist text-ink-2">
                      <tr><th className="px-3 py-2">alias</th><th className="px-3 py-2">calls</th><th className="px-3 py-2">live</th><th className="px-3 py-2">cache</th><th className="px-3 py-2">median_ms</th><th className="px-3 py-2">429</th><th className="px-3 py-2">fallback</th></tr>
                    </thead>
                    <tbody>
                      {d.aliases.map((a) => (
                        <tr key={a.alias} className="border-b border-hair">
                          <td className="px-3 py-2">{a.alias}</td>
                          <td className="px-3 py-2">{a.calls}</td>
                          <td className="px-3 py-2">{a.live_calls}</td>
                          <td className="px-3 py-2">{a.cache_hits}</td>
                          <td className="px-3 py-2">{a.median_latency_ms != null ? a.median_latency_ms.toFixed(0) : '—'}</td>
                          <td className="px-3 py-2">{a.http_429_retries}</td>
                          <td className="px-3 py-2">{a.fallbacks}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {tileId === 'comparisons' && d && (
            <div className="space-y-3">
              {Object.entries(d.comparisons).map(([k, p]) => (
                <div key={k} className="rounded-card border border-hair p-4">
                  <div className="flex items-center justify-between">
                    <Mono className="text-sm text-ink">{k}</Mono>
                    <Chip s={p.differences > 0 ? 'bad' : p.compared > 0 ? 'ok' : 'idle'} mono>
                      {p.compared > 0 ? `${p.differences} diff / ${p.compared} compared` : 'not_compared'}
                    </Chip>
                  </div>
                  <div className="mono mt-2 text-xs text-ink-2">
                    statuses: {Object.entries(p.statuses).map(([s, n]) => `${s}=${n}`).join(', ')}
                  </div>
                </div>
              ))}
            </div>
          )}

          {tileId === 'changes' && (
            <div className="space-y-3">
              {changes.isLoading && <Skel className="h-40" />}
              {changes.data && changes.data.items.map((c) => (
                <div key={c.id} className="rounded-card border border-hair p-4">
                  <div className="flex items-center gap-2">
                    <Mono className="text-xs text-pine">{c.id}</Mono>
                    <Chip s="idle" mono>{c.type_label ?? c.type}</Chip>
                    {c.needs_approval && <Chip s="warn" mono>needs_approval</Chip>}
                  </div>
                  <div className="mono mt-2 grid grid-cols-2 gap-3 text-xs">
                    <div className="rounded-md bg-mist p-2">current: {c.current_state_raw ?? '∅'}</div>
                    <div className="rounded-md bg-ivory-medium p-2">required: {c.required_state_raw ?? '∅'}</div>
                  </div>
                  {c.why && <p className="mt-2 text-xs text-ink-2">{c.why}</p>}
                </div>
              ))}
            </div>
          )}

          {tileId === 'donut' && d && (
            <div className="space-y-6">
              <Donut size={200} parts={[{ label: 'VERIFIED', value: d.verified ?? 0, color: PALETTE.success }, { label: 'DISPUTED', value: d.disputed ?? 0, color: PALETTE.review }, { label: 'QUARANTINED', value: d.quarantined ?? 0, color: PALETTE.danger }]} />
              <div className="space-y-1">
                <KV k="VERIFIED" v={d.verified == null ? NOT_REPORTED : `${d.verified} (${d.obligations ? pct(d.verified / d.obligations) : '—'})`} />
                <KV k="DISPUTED" v={d.disputed == null ? NOT_REPORTED : `${d.disputed} (${d.obligations ? pct(d.disputed / d.obligations) : '—'})`} />
                <KV k="QUARANTINED" v={d.quarantined == null ? NOT_REPORTED : `${d.quarantined} (${d.obligations ? pct(d.quarantined / d.obligations) : '—'})`} />
              </div>
            </div>
          )}

          {tileId === 'trend' && (
            <div className="space-y-6">
              <div className="h-[260px]">
                <Trend points={trend.map((p) => ({ label: `${p.display_name.slice(0, 18)} ${fmtDateTime(p.created_at)}`, obligations: p.obligations, verified: p.verified }))} />
              </div>
              <table className="mono w-full text-left text-xs">
                <thead className="border-b border-hair bg-mist text-ink-2">
                  <tr><th className="px-3 py-2">run</th><th className="px-3 py-2">created_at</th><th className="px-3 py-2">status</th><th className="px-3 py-2">obligations</th><th className="px-3 py-2">verified</th><th className="px-3 py-2">disputed</th></tr>
                </thead>
                <tbody>
                  {trend.map((p) => (
                    <tr key={p.run_id} className={clsx('border-b border-hair', p.run_id === runId && 'bg-ivory-medium')}>
                      <td className="max-w-[260px] truncate px-3 py-2">{p.display_name}</td>
                      <td className="px-3 py-2">{fmtDateTime(p.created_at)}</td>
                      <td className="px-3 py-2">{p.status}</td>
                      <td className="px-3 py-2">{p.obligations ?? '—'}</td>
                      <td className="px-3 py-2">{p.verified ?? '—'}</td>
                      <td className="px-3 py-2">{p.disputed ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </motion.div>
    </div>,
    document.body,
  );
}
