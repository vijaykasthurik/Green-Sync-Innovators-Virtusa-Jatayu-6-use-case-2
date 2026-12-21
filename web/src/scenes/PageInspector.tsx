import clsx from 'clsx';
import { AnimatePresence, motion } from 'framer-motion';
import { Check, ChevronDown, ChevronUp, Minus, Plus, RotateCcw } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useRun } from '@/api/queries';
import { pageImage, usePageDetail, usePagesTable, useReviews } from '@/api/studio';
import type { Fragment, PageDetail, PageRow } from '@/api/types';
import { EASE } from '@/lib/motion';
import { Scene } from '@/shell/Shell';
import { Btn, Chip, Failure, Label, Mono, Skel, Tip } from '@/ui/kit';

const BUCKET: Record<string, { s: 'ok' | 'bad' | 'warn' | 'idle'; ring: string }> = {
  TEXT_ONLY: { s: 'ok', ring: 'ring-ok' },
  OCR_NEEDED: { s: 'bad', ring: 'ring-bad' },
  HYBRID: { s: 'warn', ring: 'ring-warn' },
  EMPTY: { s: 'idle', ring: 'ring-idle' },
};

// ------------------------------------------------------------------ metrics

function RatioBar({ name, value, threshold, kind }: { name: string; value: number; threshold?: number; kind?: 'min' | 'max' }) {
  const v = Math.max(0, Math.min(1, value));
  const breach = threshold !== undefined && (kind === 'max' ? value > threshold : value < threshold);
  return (
    <div className="grid grid-cols-[132px_1fr_56px] items-center gap-3 text-xs">
      <Mono className="truncate text-ink-2">{name}</Mono>
      <div className="relative h-1.5 rounded-full bg-mist">
        <div className={clsx('absolute h-full rounded-full', breach ? 'bg-warn' : 'grad-fill')} style={{ width: `${v * 100}%` }} />
        {threshold !== undefined && (
          <Tip content={<span className="mono">{kind === 'max' ? 'max' : 'min'} threshold {threshold}</span>}>
            <span tabIndex={0} role="img" className="absolute -top-1 h-3.5 w-px bg-ink" style={{ left: `${Math.min(1, threshold) * 100}%` }} aria-label={`threshold ${threshold}`} />
          </Tip>
        )}
      </div>
      <Mono className="text-right text-ink">{value.toFixed(3)}</Mono>
    </div>
  );
}

function Count({ name, value, note }: { name: string; value: number | string; note?: string }) {
  return (
    <div className="grid grid-cols-[132px_1fr] items-baseline gap-3 text-xs">
      <Mono className="text-ink-2">{name}</Mono>
      <Mono className="text-ink">{value}{note && <span className="text-ink-3"> · {note}</span>}</Mono>
    </div>
  );
}

function Metrics({ d, onReview, reviewing }: { d: PageDetail; onReview: (v: boolean) => void; reviewing: boolean }) {
  const t = Object.fromEntries(d.thresholds.map((x) => [x.name, x.value]));
  const s = d.signals;
  return (
    <div tabIndex={0} className="solid scroll-panel flex h-full min-h-0 flex-col gap-4 p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Label>Page {d.page}</Label>
          <div className="mt-1 flex items-center gap-2">
            <Chip s={BUCKET[d.bucket]?.s ?? 'idle'} mono>{d.bucket}</Chip>
          </div>
          <Mono className="mt-1 block text-xs text-ink-2">reason="{d.reason}"</Mono>
        </div>
        <Btn size="sm" className="shrink-0 whitespace-nowrap" kind={d.reviewed ? 'solid' : 'grad'} icon={Check} busy={reviewing} onClick={() => onReview(!d.reviewed)} aria-pressed={d.reviewed}>
          {d.reviewed ? 'Reviewed' : 'Mark reviewed'}
        </Btn>
      </div>
      <section className="space-y-2">
        <Label>PageSignals · measure()</Label>
        <Count name="char_count" value={s.char_count} note={`empty<${t.empty_max_chars} · poor<${t.poor_text_max_chars}`} />
        <RatioBar name="text_coverage" value={s.text_coverage} threshold={t.min_text_coverage} kind="min" />
        <Count name="image_count" value={s.image_count} />
        <RatioBar name="image_coverage" value={s.image_coverage} threshold={t.min_image_coverage} kind="max" />
        <RatioBar name="garble_ratio" value={s.garble_ratio} threshold={t.max_garble_ratio} kind="max" />
        <RatioBar name="alnum_ratio" value={s.alnum_ratio} threshold={t.min_alnum_ratio} kind="min" />
        <Count name="thin_vector_count" value={s.thin_vector_count} note={`outlined≥${t.min_thin_vectors_outlined}`} />
        <Count name="native_table_count" value={s.native_table_count} />
        <Count name="rotation" value={`${s.rotation}°`} />
        <Count name="page size" value={`${d.width_pt} × ${d.height_pt} pt`} />
      </section>
      <section className="space-y-1.5">
        <Label>route() · ocr_regions</Label>
        {d.ocr_regions.length ? d.ocr_regions.map((r, i) => <Mono key={i} className="block text-xs text-ink">[{r.map((x) => x.toFixed(1)).join(', ')}]</Mono>) : <Mono className="text-xs text-ink-3">[]</Mono>}
      </section>
      <section className="space-y-1.5">
        <Label>Fragments · {d.fragments}</Label>
        <Count name="clauses" value={d.clauses} />
        <Count name="min confidence" value={d.min_confidence != null ? d.min_confidence.toFixed(4) : '—'} />
        <Count name="native / ocr" value={`${d.fragment_list.filter((f) => f.source === 'native').length} / ${d.fragment_list.filter((f) => f.source === 'ocr').length}`} />
      </section>
      {d.ocr_checks.length > 0 && (
        <section className="space-y-2">
          <Label>ocr_region_check</Label>
          {d.ocr_checks.map((c, i) => (
            <div key={i} className="mono rounded-chip border border-hair p-2 text-xs">
              <div className="flex justify-between"><span className="text-ink-2">region {c.region_index ?? i}</span><Chip s={c.gate_passed ? 'ok' : 'bad'} mono>gate {c.gate_passed ? 'passed' : 'failed'}</Chip></div>
              <div className="mt-1 text-ink">mean_confidence={c.mean_confidence?.toFixed(4) ?? '—'}</div>
              <div className="text-ink-2">fell_back={String(c.fell_back)} · {c.selection_reason ?? '—'}</div>
              {(c.gate_failures.length > 0 || c.quality_warnings.length > 0) && <div className="text-warn-ink">{[...c.gate_failures, ...c.quality_warnings].join(', ')}</div>}
            </div>
          ))}
        </section>
      )}
      {d.clause_spans.length > 0 && (
        <section className="space-y-1.5">
          <Label>Clauses on this page</Label>
          {d.clause_spans.map((c) => (
            <div key={String(c.clause_id)} className="mono text-xs">
              <div className="text-ink">{String(c.clause)} <span className="text-ink-3">[{String(c.char_start)}–{String(c.char_end)}]</span></div>
              <div className="truncate text-ink-3" title={String(c.clause_id)}>{String(c.clause_id)}</div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ page canvas with overlay

type Layer = 'native' | 'ocr' | 'regions' | 'clauses';

function Overlay({ d, runId }: { d: PageDetail; runId: string }) {
  const [layers, setLayers] = useState<Record<Layer, boolean>>({ native: true, ocr: true, regions: true, clauses: false });
  const [hover, setHover] = useState<Fragment | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [d.page]);
  const clauses = useMemo(() => {
    const m = new Map<string, number[]>();
    for (const f of d.fragment_list) {
      if (!f.clause_id) continue;
      const b = m.get(f.clause_id);
      const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = f.bbox;
      m.set(f.clause_id, b ? [Math.min(b[0] ?? x0, x0), Math.min(b[1] ?? y0, y0), Math.max(b[2] ?? x1, x1), Math.max(b[3] ?? y1, y1)] : [x0, y0, x1, y1]);
    }
    return [...m.entries()];
  }, [d.fragment_list]);
  const toggle = (k: Layer) => setLayers((l) => ({ ...l, [k]: !l[k] }));

  return (
    <div className="solid relative flex h-full min-h-0 flex-col overflow-hidden">
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-hair px-4 py-2.5">
        {(['native', 'ocr', 'regions', 'clauses'] as Layer[]).map((k) => (
          <button key={k} type="button" aria-pressed={layers[k]} onClick={() => toggle(k)} className={clsx('mono flex items-center gap-1.5 rounded-chip border px-2 py-1 text-xs', layers[k] ? 'border-ink bg-ink text-white' : 'border-hair text-ink-2 hover:bg-mist')}>
            <span className={clsx('h-2 w-3 rounded-sm', k === 'native' && 'bg-ok', k === 'ocr' && 'border border-dashed border-bad', k === 'regions' && 'border-2 border-dashed border-bad', k === 'clauses' && 'border border-g2')} aria-hidden />
            {k === 'regions' ? 'ocr_regions' : k === 'clauses' ? 'clause boundaries' : k}
          </button>
        ))}
        <div className="ml-auto flex items-center gap-1">
          <Btn size="sm" kind="ghost" icon={Minus} aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.6, z - 0.25))} />
          <Mono className="w-12 text-center text-xs">{Math.round(zoom * 100)}%</Mono>
          <Btn size="sm" kind="ghost" icon={Plus} aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(4, z + 0.25))} />
          <Btn size="sm" kind="ghost" icon={RotateCcw} aria-label="Reset view" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }} />
        </div>
      </div>
      <div
        className="relative min-h-0 flex-1 cursor-grab overflow-hidden bg-mist active:cursor-grabbing"
        onWheel={(e) => setZoom((z) => Math.min(4, Math.max(0.6, z - e.deltaY * 0.0015)))}
        onPointerDown={(e) => { drag.current = { x: e.clientX - pan.x, y: e.clientY - pan.y }; }}
        onPointerMove={(e) => { if (drag.current) setPan({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y }); }}
        onPointerUp={() => { drag.current = null; }}
        onPointerLeave={() => { drag.current = null; }}
      >
        <div className="absolute inset-0 flex items-center justify-center p-4">
          <div className="relative h-full shadow-card" style={{ aspectRatio: `${d.width_pt} / ${d.height_pt}`, transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, transition: drag.current ? undefined : 'transform 200ms cubic-bezier(.2,.8,.2,1)' }}>
            <img src={pageImage(runId, d.page, 130)} alt={`Page ${d.page} of the circular`} className="h-full w-full select-none bg-white" draggable={false} />
            <svg viewBox={`0 0 ${d.width_pt} ${d.height_pt}`} className="absolute inset-0 h-full w-full" role="img" aria-label={`Overlay: ${d.fragment_list.length} fragments`}>
              {layers.regions && d.ocr_regions.map((r, i) => {
                const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = r;
                return <rect key={`r${i}`} x={x0 + 1} y={y0 + 1} width={x1 - x0 - 2} height={y1 - y0 - 2} fill="none" stroke="#EF4444" strokeWidth={2} strokeDasharray="8 5" opacity={0.7} />;
              })}
              {layers.clauses && clauses.map(([cid, [x0 = 0, y0 = 0, x1 = 0, y1 = 0]]) => (
                <rect key={cid} x={x0 - 3} y={y0 - 3} width={x1 - x0 + 6} height={y1 - y0 + 6} fill="rgba(124,58,237,.04)" stroke="#7C3AED" strokeWidth={1} rx={2} />
              ))}
              {d.fragment_list.map((f, i) => {
                if ((f.source === 'native' && !layers.native) || (f.source === 'ocr' && !layers.ocr)) return null;
                const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = f.bbox;
                const ocr = f.source === 'ocr';
                return (
                  <rect key={i} x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx={1}
                    fill={hover === f ? (ocr ? 'rgba(239,68,68,.16)' : 'rgba(16,185,129,.16)') : 'transparent'}
                    stroke={ocr ? '#EF4444' : '#10B981'} strokeWidth={hover === f ? 1.6 : 1} strokeDasharray={ocr ? '4 3' : undefined}
                    onMouseEnter={() => setHover(f)} onMouseLeave={() => setHover(null)} className="cursor-help" />
                );
              })}
            </svg>
          </div>
        </div>
        <AnimatePresence>
          {hover && (
            <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} className="glass pointer-events-none absolute bottom-4 left-4 right-4 rounded-card p-3">
              <div className="mono flex flex-wrap gap-x-4 text-xs text-ink-2">
                <span className={hover.source === 'ocr' ? 'text-bad-ink' : 'text-ok-ink'}>source={hover.source}</span>
                <span>confidence={hover.confidence.toFixed(4)}</span>
                <span>block={hover.block_index ?? '—'}</span>
                <span>groundable={String(hover.groundable)}</span>
                {hover.low_confidence && <span className="text-warn-ink">low_confidence</span>}
                {hover.lexical_doubt && <span className="text-warn-ink">lexical_doubt</span>}
                <span>bbox=[{hover.bbox.map((x) => x.toFixed(1)).join(', ')}]</span>
              </div>
              <div className="mono mt-1 text-xs text-ink-2">{hover.clause} · {hover.clause_id}</div>
              <p className="mt-1.5 line-clamp-3 text-sm text-ink">{hover.text}</p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ strip + drawer

function Strip({ rows, runId, current, total }: { rows: PageRow[]; runId: string; current: number; total: number }) {
  const nav = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>(`[data-p="${current}"]`)?.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' });
  }, [current]);
  return (
    <div tabIndex={0} ref={ref} className="scroll-panel flex shrink-0 gap-2 overflow-x-auto px-1.5 pb-1.5 pt-1.5" role="tablist" aria-label="Pages">
      {Array.from({ length: total }, (_, i) => i + 1).map((p) => {
        const row = rows.find((r) => r.page === p);
        return (
          <button key={p} data-p={p} type="button" role="tab" aria-selected={p === current} aria-label={`Page ${p}${row ? `: ${row.bucket}` : ''}`} onClick={() => nav(`/runs/${runId}/pages/${p}`, { replace: true })}
            className={clsx('relative h-[74px] w-[56px] shrink-0 overflow-hidden rounded-[8px] bg-white ring-2 transition-transform duration-200', row ? BUCKET[row.bucket]?.ring : 'ring-hair', p === current ? 'scale-105 ring-offset-2 ring-offset-white' : 'opacity-80 hover:opacity-100')}>
            <img src={pageImage(runId, p, 36)} alt="" className="h-full w-full object-cover" loading="lazy" />
            <span className="mono absolute bottom-0 inset-x-0 bg-white/85 text-[10px]">{p}</span>
            {row?.reviewed && <Check className="absolute right-0.5 top-0.5 h-3.5 w-3.5 rounded-full bg-ok p-0.5 text-white" strokeWidth={3} aria-label="reviewed" />}
          </button>
        );
      })}
    </div>
  );
}

type SortKey = 'page' | 'bucket' | 'char_count' | 'text_coverage' | 'image_coverage' | 'fragments' | 'min_confidence';

function AllPages({ rows, runId, onClose }: { rows: PageRow[]; runId: string; onClose: () => void }) {
  const nav = useNavigate();
  const [sort, setSort] = useState<{ k: SortKey; dir: 1 | -1 }>({ k: 'page', dir: 1 });
  const [filter, setFilter] = useState<string>('all');
  const val = (r: PageRow, k: SortKey): number | string => (k === 'page' ? r.page : k === 'bucket' ? r.bucket : k === 'fragments' ? r.fragments : k === 'min_confidence' ? r.min_confidence ?? 2 : r.signals[k]);
  const shown = rows.filter((r) => filter === 'all' || r.bucket === filter).sort((a, b) => {
    const x = val(a, sort.k);
    const y = val(b, sort.k);
    return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
  });
  const th = (k: SortKey, label: string) => (
    <th className="px-3 py-2 text-left font-medium">
      <button type="button" onClick={() => setSort((s) => ({ k, dir: s.k === k ? (-s.dir as 1 | -1) : 1 }))} className="mono hover:text-ink">{label}{sort.k === k ? (sort.dir === 1 ? ' ↑' : ' ↓') : ''}</button>
    </th>
  );
  return (
    <motion.div initial={{ y: '100%' }} animate={{ y: 0 }} exit={{ y: '100%' }} transition={{ duration: 0.35, ease: EASE }} className="glass absolute inset-x-0 bottom-0 z-30 flex h-[58%] flex-col rounded-t-panel p-4">
      <div className="mb-3 flex items-center gap-3">
        <Label>All pages · {rows.length}</Label>
        <div className="flex gap-1">
          {['all', 'TEXT_ONLY', 'OCR_NEEDED', 'HYBRID', 'EMPTY'].map((b) => (
            <button key={b} type="button" aria-pressed={filter === b} onClick={() => setFilter(b)} className={clsx('mono rounded-md px-2 py-0.5 text-[11px]', filter === b ? 'bg-ink text-white' : 'text-ink-2 hover:bg-white/70')}>{b}</button>
          ))}
        </div>
        <Btn size="sm" kind="ghost" icon={ChevronDown} className="ml-auto" onClick={onClose}>Close</Btn>
      </div>
      <div tabIndex={0} className="scroll-panel min-h-0 flex-1 rounded-card bg-white">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-mist text-ink-2">
            <tr>{th('page', 'page')}{th('bucket', 'bucket')}{th('char_count', 'char_count')}{th('text_coverage', 'text_cov')}{th('image_coverage', 'image_cov')}<th className="mono px-3 py-2 text-left font-medium">garble</th><th className="mono px-3 py-2 text-left font-medium">alnum</th><th className="mono px-3 py-2 text-left font-medium">tables</th>{th('fragments', 'fragments')}{th('min_confidence', 'min_conf')}<th className="mono px-3 py-2 text-left font-medium">reason</th><th className="mono px-3 py-2 text-left font-medium">reviewed</th></tr>
          </thead>
          <tbody className="mono">
            {shown.map((r) => (
              <tr key={r.page} tabIndex={0} onClick={() => { nav(`/runs/${runId}/pages/${r.page}`, { replace: true }); onClose(); }} onKeyDown={(e) => e.key === 'Enter' && nav(`/runs/${runId}/pages/${r.page}`, { replace: true })} className="cursor-pointer border-t border-hair hover:bg-[#F5F3FF]">
                <td className="px-3 py-1.5">{r.page}</td>
                <td className="px-3 py-1.5"><Chip s={BUCKET[r.bucket]?.s ?? 'idle'} mono>{r.bucket}</Chip></td>
                <td className="px-3 py-1.5">{r.signals.char_count}</td>
                <td className="px-3 py-1.5">{r.signals.text_coverage.toFixed(3)}</td>
                <td className="px-3 py-1.5">{r.signals.image_coverage.toFixed(3)}</td>
                <td className="px-3 py-1.5">{r.signals.garble_ratio.toFixed(3)}</td>
                <td className="px-3 py-1.5">{r.signals.alnum_ratio.toFixed(3)}</td>
                <td className="px-3 py-1.5">{r.signals.native_table_count}</td>
                <td className="px-3 py-1.5">{r.fragments}</td>
                <td className="px-3 py-1.5">{r.min_confidence?.toFixed(4) ?? '—'}</td>
                <td className="max-w-[220px] truncate px-3 py-1.5 text-ink-2">{r.reason}</td>
                <td className="px-3 py-1.5">{r.reviewed ? '✓' : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </motion.div>
  );
}

// ------------------------------------------------------------------ scene

export default function PageInspector() {
  const { id = '', page = '1' } = useParams();
  const n = Math.max(1, Number(page) || 1);
  const nav = useNavigate();
  const run = useRun(id);
  const table = usePagesTable(id);
  const ready = !!table.data?.rows.some((r) => r.page === n);
  const detail = usePageDetail(id, n, ready);
  const reviews = useReviews(id);
  const [drawer, setDrawer] = useState(false);
  const total = run.data?.pages ?? table.data?.total ?? 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') return;
      if (e.key === 'ArrowRight' && n < total) nav(`/runs/${id}/pages/${n + 1}`, { replace: true });
      if (e.key === 'ArrowLeft' && n > 1) nav(`/runs/${id}/pages/${n - 1}`, { replace: true });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [n, total, id, nav]);

  if (run.isError) return <Scene><Failure message={run.error.message} /></Scene>;
  const rows = table.data?.rows ?? [];

  return (
    <Scene>
      <div className="relative flex h-full min-h-0 flex-col gap-3">
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            <Label>Page inspector · Track A</Label>
            <h1 className="truncate text-xl">{run.data?.display_name} <span className="mono text-ink-2">p{n}/{total || '…'}</span></h1>
          </div>
          <div className="flex items-center gap-2">
            {table.data && !table.data.ready && <Mono className="text-xs text-ink-2">measure()+route(): {table.data.done}/{table.data.total}</Mono>}
            {reviews.data && <Mono className="text-xs text-ink-2">{Object.values(reviews.data.pages).filter(Boolean).length}/{total} reviewed</Mono>}
            <Btn size="sm" kind="solid" icon={ChevronUp} onClick={() => setDrawer(true)} disabled={!rows.length}>All pages</Btn>
          </div>
        </div>
        {total > 0 && <Strip rows={rows} runId={id} current={n} total={total} />}
        <div className="grid min-h-0 flex-1 grid-cols-[400px_minmax(0,1fr)] gap-3">
          {detail.data ? (
            <Metrics d={detail.data} reviewing={reviews.set.isPending} onReview={(v) => reviews.set.mutate({ page: n, reviewed: v }, { onSuccess: () => void detail.refetch() })} />
          ) : detail.isError ? <Failure message={detail.error.message} onRetry={() => void detail.refetch()} /> : <Skel className="h-full" />}
          {detail.data ? <Overlay d={detail.data} runId={id} /> : <Skel className="h-full" />}
        </div>
        <AnimatePresence>{drawer && <AllPages rows={rows} runId={id} onClose={() => setDrawer(false)} />}</AnimatePresence>
      </div>
    </Scene>
  );
}
