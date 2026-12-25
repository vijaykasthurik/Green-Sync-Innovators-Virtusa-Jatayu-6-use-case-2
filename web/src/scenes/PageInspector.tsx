import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Check, ChevronDown, ChevronUp, Minus, Plus, RotateCcw, X } from 'lucide-react';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useRun } from '@/api/queries';
import { useAuth } from '@/auth/AuthContext';
import { pageImage, useAuditS, usePageDetail, usePagesTable, useReviews } from '@/api/studio';
import type { Fragment, PageDetail, PageRow } from '@/api/types';
import { humanClause, humanLabel } from '@/lib/labels';
import { EASE } from '@/lib/motion';
import { commandCenterUrl, inspectorUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { PALETTE } from '@/theme/palette';
import { Btn, Chip, Empty, Failure, Label, Loading, Mono, Skel, Tip, useWait } from '@/ui/kit';
import { RunHeader } from './RunHeader';

const BUCKET: Record<string, { dot: string; ring: string; label: string }> = {
  TEXT_ONLY: { dot: 'bg-ok', ring: 'ring-ok', label: 'Native text' },
  OCR_NEEDED: { dot: 'bg-bad', ring: 'ring-bad', label: 'OCR' },
  HYBRID: { dot: 'bg-warn', ring: 'ring-warn', label: 'Mixed (native + OCR)' },
  EMPTY: { dot: 'bg-ink-300', ring: 'ring-idle', label: 'Empty' },
};

// ------------------------------------------------------------------ metrics

function RatioBar({ name, value, threshold, kind }: { name: string; value: number; threshold?: number; kind?: 'min' | 'max' }) {
  const v = Math.max(0, Math.min(1, value));
  const breach = threshold !== undefined && (kind === 'max' ? value > threshold : value < threshold);
  return (
    <div className="space-y-1 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium text-ink-2">{name}</span>
        <span className="flex items-center gap-2">
          {threshold !== undefined && (
            <Mono className="text-[11px] text-ink-3">
              {kind === 'max' ? 'max' : 'min'} {threshold}
            </Mono>
          )}
          <Mono className="text-ink">{value.toFixed(3)}</Mono>
        </span>
      </div>
      <div className="relative h-1.5 rounded-full bg-mist">
        <div className={clsx('absolute h-full rounded-full', breach ? 'bg-warn' : 'grad-fill')} style={{ width: `${v * 100}%` }} />
        {threshold !== undefined && (
          <Tip content={<span className="mono">{kind === 'max' ? 'max' : 'min'} threshold {threshold}</span>}>
            <span
              tabIndex={0}
              role="img"
              className="absolute -top-1 h-3.5 w-0.5 bg-ink"
              style={{ left: `${Math.min(1, threshold) * 100}%` }}
              aria-label={`threshold ${threshold}`}
            />
          </Tip>
        )}
      </div>
    </div>
  );
}

function MetricRow({ name, value, note }: { name: string; value: number | string; note?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-2 text-xs">
      <span className="text-ink-2">{name}</span>
      <Mono className="text-ink">
        {value}
        {note && <span className="text-ink-3"> · {note}</span>}
      </Mono>
    </div>
  );
}

function MetricsPanel({ d, onReview, reviewing }: { d: PageDetail; onReview?: (v: boolean) => void; reviewing: boolean }) {
  const t = Object.fromEntries(d.thresholds.map((x) => [x.name, x.value]));
  const s = d.signals;
  const bucket = BUCKET[d.bucket] ?? { dot: 'bg-ink-300', ring: 'ring-idle', label: humanLabel(d.bucket).label };
  const reasonText = humanLabel(d.reason).label;

  return (
    <div className="flex flex-col gap-4 rounded-[12px] border border-line bg-white p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Label>Page {d.page}</Label>
          <div className="mt-1.5 flex items-center gap-2">
            <span className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs font-medium text-ink" title={d.bucket}>
              <span className={clsx('h-2 w-2 rounded-full', bucket.dot)} aria-hidden />
              <span>{bucket.label}</span>
            </span>
          </div>
          <p className="mt-1.5 text-xs text-ink-2" title={d.reason}>{reasonText}</p>
        </div>
        {onReview && <Btn
          size="sm"
          className="shrink-0 whitespace-nowrap"
          kind="solid"
          icon={Check}
          busy={reviewing}
          onClick={() => onReview(!d.reviewed)}
          aria-pressed={d.reviewed}
        >
          {d.reviewed ? 'Reviewed' : 'Mark reviewed'}
        </Btn>}
      </div>

      {/* Text */}
      <section className="space-y-2.5 rounded-[12px] border border-hair bg-surface-subtle/60 p-3.5">
        <Label>Text</Label>
        <MetricRow name="Character count" value={s.char_count} note={`empty<${t.empty_max_chars} · poor<${t.poor_text_max_chars}`} />
        <RatioBar name="Text coverage" value={s.text_coverage} threshold={t.min_text_coverage} kind="min" />
        <RatioBar name="Alphanumeric ratio" value={s.alnum_ratio} threshold={t.min_alnum_ratio} kind="min" />
        <RatioBar name="Garble ratio" value={s.garble_ratio} threshold={t.max_garble_ratio} kind="max" />
      </section>

      {/* Images */}
      <section className="space-y-2.5 rounded-[12px] border border-hair bg-surface-subtle/60 p-3.5">
        <Label>Images</Label>
        <MetricRow name="Image count" value={s.image_count} />
        <RatioBar name="Image coverage" value={s.image_coverage} threshold={t.min_image_coverage} kind="max" />
      </section>

      {/* Layout */}
      <section className="space-y-2 rounded-[12px] border border-hair bg-surface-subtle/60 p-3.5">
        <Label>Layout</Label>
        <MetricRow name="Thin vectors" value={s.thin_vector_count} note={`outlined≥${t.min_thin_vectors_outlined}`} />
        <MetricRow name="Native tables" value={s.native_table_count} />
        <MetricRow name="Rotation" value={`${s.rotation}°`} />
        <MetricRow name="Page size" value={`${d.width_pt} × ${d.height_pt} pt`} />
      </section>

      {/* OCR Regions */}
      <section className="space-y-2">
        <Label>OCR regions</Label>
        {d.ocr_regions.length > 0 ? (
          <div className="space-y-1.5">
            {d.ocr_regions.map((r, i) => (
              <div key={i} className="rounded-[10px] border border-bad-border bg-bad-bg/40 px-3 py-2 text-xs">
                <span className="font-medium text-bad-ink">Region {i + 1}</span>
                <Mono className="mt-0.5 block text-[11px] text-ink-2">[{r.map((x) => x.toFixed(1)).join(', ')}]</Mono>
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-[10px] border border-hair bg-surface-subtle px-3 py-2 text-xs text-ink-3">
            No OCR regions
          </div>
        )}
      </section>

      {/* Fragments summary */}
      <section className="space-y-2">
        <Label>Fragments · {d.fragments}</Label>
        <MetricRow name="Clauses" value={d.clauses} />
        <MetricRow name="Min confidence" value={d.min_confidence != null ? d.min_confidence.toFixed(4) : '—'} />
        <MetricRow
          name="Native / OCR"
          value={`${d.fragment_list.filter((f) => f.source === 'native').length} / ${d.fragment_list.filter((f) => f.source === 'ocr').length}`}
        />
      </section>

      {d.ocr_checks.length > 0 && (
        <section className="space-y-2">
          <Label>OCR region checks</Label>
          {d.ocr_checks.map((c, i) => (
            <div key={i} className="rounded-[10px] border border-line bg-white p-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-ink-2">Region {(c.region_index ?? i) + 1}</span>
                <Chip s={c.gate_passed ? 'ok' : 'bad'}>{c.gate_passed ? 'Gate passed' : 'Gate failed'}</Chip>
              </div>
              <Mono className="mt-1 block text-ink">mean_conf={c.mean_confidence?.toFixed(4) ?? '—'}</Mono>
              {c.selection_reason && <div className="mt-0.5 text-ink-2">{humanLabel(c.selection_reason).label}</div>}
            </div>
          ))}
        </section>
      )}

      {d.clause_spans.length > 0 && (
        <section className="space-y-1.5">
          <Label>Clauses on this page</Label>
          {d.clause_spans.map((c) => (
            <div key={String(c.clause_id)} className="rounded-[8px] border border-hair px-2.5 py-1.5 text-xs">
              <div className="font-medium text-ink">{humanClause(String(c.clause), d.page)}</div>
              <Mono className="text-[11px] text-ink-3">[{String(c.char_start)}–{String(c.char_end)}]</Mono>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ page canvas with overlay

type Layer = 'native' | 'ocr' | 'regions' | 'clauses';

function PageViewer({ d, runId }: { d: PageDetail; runId: string }) {
  const reducedMotion = useReducedMotion();
  const [layers, setLayers] = useState<Record<Layer, boolean>>({ native: true, ocr: true, regions: true, clauses: false });
  const [hover, setHover] = useState<Fragment | null>(null);
  const [selected, setSelected] = useState<Fragment | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const pageBoxRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const [popPos, setPopPos] = useState<{ left: number; top: number; width: number }>({ left: 16, top: 16, width: 360 });

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelected(null);
  }, [d.page]);

  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelected(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selected]);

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
  const activeFrag = selected ?? hover;
  const dpi = zoom > 2.2 ? 240 : zoom > 1.3 ? 180 : 130;
  const strokeScale = 1 / Math.sqrt(Math.max(1, zoom));

  useLayoutEffect(() => {
    if (!activeFrag || !canvasRef.current || !pageBoxRef.current) return;
    const cr = canvasRef.current.getBoundingClientRect();
    const pr = pageBoxRef.current.getBoundingClientRect();
    const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = activeFrag.bbox;
    const sx = pr.width / Math.max(1, d.width_pt);
    const sy = pr.height / Math.max(1, d.height_pt);
    const fx0 = pr.left - cr.left + x0 * sx;
    const fx1 = pr.left - cr.left + x1 * sx;
    const fy0 = pr.top - cr.top + y0 * sy;
    const fy1 = pr.top - cr.top + y1 * sy;

    const popW = Math.min(Math.max(300, Math.round(280 + zoom * 80)), Math.max(240, cr.width - 24));
    const popH = popoverRef.current?.offsetHeight || 110;
    const pad = 12;
    const gap = 10;

    let left = (fx0 + fx1) / 2 - popW / 2;
    left = Math.max(pad, Math.min(cr.width - popW - pad, left));

    let top = fy1 + gap;
    if (top + popH > cr.height - pad) {
      const above = fy0 - popH - gap;
      top = above >= pad ? above : Math.max(pad, cr.height - popH - pad);
    }
    setPopPos({ left, top, width: popW });
  }, [activeFrag, zoom, pan, d.width_pt, d.height_pt]);

  const zoomAt = (nextZoom: number, clientX?: number, clientY?: number) => {
    const clamped = Math.min(4, Math.max(0.6, nextZoom));
    if (clientX != null && clientY != null && canvasRef.current) {
      const cr = canvasRef.current.getBoundingClientRect();
      const cx = clientX - (cr.left + cr.width / 2);
      const cy = clientY - (cr.top + cr.height / 2);
      const ratio = clamped / zoom;
      setPan((p) => ({
        x: cx - (cx - p.x) * ratio,
        y: cy - (cy - p.y) * ratio,
      }));
    }
    setZoom(clamped);
  };

  return (
    <div className="sticky top-[88px] flex h-[calc(100vh-112px)] flex-col self-start overflow-hidden rounded-[16px] border border-line bg-white">
      {/* Segmented toolbar + zoom controls */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5">
        <div className="inline-flex flex-wrap items-center gap-1 rounded-[12px] border border-line bg-surface-subtle p-1" role="group" aria-label="Overlay layers">
          {([
            ['native', 'Native'],
            ['ocr', 'OCR'],
            ['regions', 'OCR regions'],
            ['clauses', 'Clause boundaries'],
          ] as const).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              aria-pressed={layers[k]}
              onClick={() => toggle(k)}
              className={clsx(
                'flex items-center gap-1.5 rounded-[8px] border px-2.5 py-1 text-xs font-medium transition-colors',
                layers[k] ? 'border-brand-600 bg-[#F8FAFF] text-ink' : 'border-transparent text-ink-2 hover:bg-white hover:text-ink',
              )}
            >
              <span
                className={clsx(
                  'h-2 w-2.5 rounded-sm',
                  k === 'native' && 'bg-ok',
                  k === 'ocr' && 'border border-dashed border-bad',
                  k === 'regions' && 'border-2 border-dashed border-bad',
                  k === 'clauses' && 'border border-cyan-500',
                )}
                aria-hidden
              />
              {lbl}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1">
          <Btn size="sm" kind="ghost" icon={Minus} aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.6, z - 0.25))} />
          <Mono className="w-12 text-center text-xs">{Math.round(zoom * 100)}%</Mono>
          <Btn size="sm" kind="ghost" icon={Plus} aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(4, z + 0.25))} />
          <Btn size="sm" kind="ghost" icon={RotateCcw} aria-label="Reset view" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }} />
        </div>
      </div>

      {/* Canvas */}
      <div
        ref={canvasRef}
        className="relative min-h-0 flex-1 cursor-grab overflow-hidden bg-surface-subtle active:cursor-grabbing"
        onWheel={(e) => zoomAt(zoom - e.deltaY * 0.0015, e.clientX, e.clientY)}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX - pan.x, y: e.clientY - pan.y, moved: false };
        }}
        onPointerMove={(e) => {
          if (drag.current) {
            drag.current.moved = true;
            setPan({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y });
          }
        }}
        onPointerUp={() => {
          if (drag.current && !drag.current.moved) setSelected(null);
          drag.current = null;
        }}
        onPointerLeave={() => {
          drag.current = null;
        }}
      >
        <div className="absolute inset-0 flex items-center justify-center p-6">
          <div
            ref={pageBoxRef}
            className="relative max-h-full w-full max-w-[680px] shadow-card"
            style={{
              aspectRatio: `${d.width_pt} / ${d.height_pt}`,
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transition: drag.current || reducedMotion ? undefined : 'transform 200ms cubic-bezier(.2,.8,.2,1)',
            }}
          >
            <img src={pageImage(runId, d.page, dpi)} alt={`Page ${d.page} of the circular`} className="h-full w-full select-none rounded-sm bg-white object-contain" draggable={false} />
            <svg viewBox={`0 0 ${d.width_pt} ${d.height_pt}`} className="absolute inset-0 h-full w-full" role="img" aria-label={`Overlay: ${d.fragment_list.length} fragments`}>
              {layers.regions && d.ocr_regions.map((r, i) => {
                const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = r;
                return <rect key={`r${i}`} x={x0 + 1} y={y0 + 1} width={x1 - x0 - 2} height={y1 - y0 - 2} fill="none" stroke={PALETTE.inspector.ocrStroke} strokeWidth={2 * strokeScale} strokeDasharray="8 5" opacity={0.7} />;
              })}
              {layers.clauses && clauses.map(([cid, [x0 = 0, y0 = 0, x1 = 0, y1 = 0]]) => (
                <rect key={cid} x={x0 - 3} y={y0 - 3} width={x1 - x0 + 6} height={y1 - y0 + 6} fill={PALETTE.inspector.clauseFill} stroke={PALETTE.inspector.clauseStroke} strokeOpacity={0.6} strokeWidth={strokeScale} rx={2} />
              ))}
              {d.fragment_list.map((f, i) => {
                if ((f.source === 'native' && !layers.native) || (f.source === 'ocr' && !layers.ocr)) return null;
                const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = f.bbox;
                const ocr = f.source === 'ocr';
                const active = activeFrag === f;
                return (
                  <rect
                    key={i}
                    x={x0}
                    y={y0}
                    width={x1 - x0}
                    height={y1 - y0}
                    rx={1}
                    fill={active ? (ocr ? PALETTE.inspector.ocrFillHover : PALETTE.inspector.nativeFillHover) : 'transparent'}
                    stroke={ocr ? PALETTE.inspector.ocrStroke : PALETTE.inspector.nativeStroke}
                    strokeWidth={(active ? 2 : 1.5) * strokeScale}
                    strokeDasharray={ocr ? '4 3' : undefined}
                    onMouseEnter={() => setHover(f)}
                    onMouseLeave={() => setHover(null)}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      setSelected(f);
                    }}
                    className="cursor-pointer"
                  />
                );
              })}
            </svg>
          </div>
        </div>

        {/* Click/Hover Fragment Popover — anchored to the selected/hovered bbox and zoom-sized */}
        <AnimatePresence>
          {activeFrag && (
            <motion.div
              ref={popoverRef}
              initial={reducedMotion ? false : { opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reducedMotion ? undefined : { opacity: 0 }}
              transition={{ duration: reducedMotion ? 0.001 : 0.14 }}
              style={{
                left: popPos.left,
                top: popPos.top,
                width: popPos.width,
              }}
              className={clsx(
                'glass absolute z-20 rounded-[12px] border border-line p-3.5 shadow-lift',
                selected ? 'pointer-events-auto' : 'pointer-events-none',
              )}
              role={selected ? 'dialog' : undefined}
              aria-label="Fragment details"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Chip s={activeFrag.source === 'ocr' ? 'bad' : 'ok'}>
                    {activeFrag.source === 'ocr' ? 'OCR' : 'Native'}
                  </Chip>
                  <Mono className="text-ink-2">
                    confidence={activeFrag.confidence != null ? activeFrag.confidence.toFixed(4) : '—'}
                  </Mono>
                  <span className="text-ink-2">{humanClause(activeFrag.clause, d.page)}</span>
                </div>
                {selected && (
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    aria-label="Close fragment details"
                    className="rounded-chip border border-line bg-white p-1 text-ink-2 hover:text-ink"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              <p className="mt-2 line-clamp-3 text-sm text-ink">{activeFrag.text}</p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ strip + drawer (96x128 thumbnails)

function ThumbnailStrip({ rows, runId, current, total }: { rows: PageRow[]; runId: string; current: number; total: number }) {
  const nav = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>(`[data-p="${current}"]`)?.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' });
  }, [current]);

  return (
    <div tabIndex={0} ref={ref} className="scroll-panel flex shrink-0 gap-3 overflow-x-auto px-2 py-2" role="tablist" aria-label="Pages">
      {Array.from({ length: total }, (_, i) => i + 1).map((p) => {
        const row = rows.find((r) => r.page === p);
        return (
          <button
            key={p}
            data-p={p}
            type="button"
            role="tab"
            aria-selected={p === current}
            aria-label={`Page ${p}${row ? `: ${row.bucket}` : ''}`}
            onClick={() => nav(inspectorUrl(runId, p), { replace: true })}
            className={clsx(
              'relative h-[128px] w-[96px] shrink-0 overflow-hidden rounded-[10px] bg-white ring-2 transition-transform duration-200',
              row ? BUCKET[row.bucket]?.ring : 'ring-hair',
              p === current ? 'ring-brand-600 ring-offset-2 ring-offset-white' : 'opacity-85 hover:opacity-100',
            )}
          >
            <img src={pageImage(runId, p, 36)} alt="" className="h-full w-full object-cover" loading="lazy" />
            <span className="mono absolute inset-x-0 bottom-0 bg-white/90 py-0.5 text-[11px] font-medium text-ink">{p}</span>
            {row?.reviewed && (
              <Check className="absolute right-1 top-1 h-4 w-4 rounded-full bg-ok p-0.5 text-white" strokeWidth={3} aria-label="reviewed" />
            )}
          </button>
        );
      })}
    </div>
  );
}

type SortKey = 'page' | 'bucket' | 'char_count' | 'text_coverage' | 'image_coverage' | 'fragments' | 'min_confidence';

function AllPagesDrawer({ rows, runId, onClose }: { rows: PageRow[]; runId: string; onClose: () => void }) {
  const nav = useNavigate();
  const reducedMotion = useReducedMotion();
  const [sort, setSort] = useState<{ k: SortKey; dir: 1 | -1 }>({ k: 'page', dir: 1 });
  const [filter, setFilter] = useState<string>('all');
  const val = (r: PageRow, k: SortKey): number | string =>
    k === 'page' ? r.page : k === 'bucket' ? r.bucket : k === 'fragments' ? r.fragments : k === 'min_confidence' ? r.min_confidence ?? 2 : r.signals[k];
  const shown = rows
    .filter((r) => filter === 'all' || r.bucket === filter)
    .sort((a, b) => {
      const x = val(a, sort.k);
      const y = val(b, sort.k);
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
    });

  const th = (k: SortKey, label: string) => (
    <th className="px-3 py-2 text-left font-medium">
      <button type="button" onClick={() => setSort((s) => ({ k, dir: s.k === k ? (-s.dir as 1 | -1) : 1 }))} className="hover:text-ink">
        {label}
        {sort.k === k ? (sort.dir === 1 ? ' ↑' : ' ↓') : ''}
      </button>
    </th>
  );

  return (
    <motion.div
      initial={reducedMotion ? false : { y: '100%' }}
      animate={{ y: 0 }}
      exit={reducedMotion ? undefined : { y: '100%' }}
      transition={{ duration: reducedMotion ? 0.001 : 0.22, ease: EASE }}
      className="glass absolute inset-x-0 bottom-0 z-30 flex h-[58%] flex-col rounded-t-[16px] border-t border-line p-4"
    >
      <div className="mb-3 flex items-center gap-3">
        <Label>All pages · {rows.length}</Label>
        <div className="flex gap-1">
          {['all', 'TEXT_ONLY', 'OCR_NEEDED', 'HYBRID', 'EMPTY'].map((b) => (
            <button
              key={b}
              type="button"
              aria-pressed={filter === b}
              onClick={() => setFilter(b)}
              className={clsx('rounded-md border px-2 py-0.5 text-[11px]', filter === b ? 'border-brand-600 bg-[#F8FAFF] text-ink' : 'border-transparent text-ink-2 hover:bg-white/70')}
            >
              {b === 'all' ? 'All' : humanLabel(b).label}
            </button>
          ))}
        </div>
        <Btn size="sm" kind="ghost" icon={ChevronDown} className="ml-auto" onClick={onClose}>Close</Btn>
      </div>
      <div tabIndex={0} className="scroll-panel min-h-0 flex-1 rounded-[12px] border border-line bg-white">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-surface-subtle text-ink-2">
            <tr>
              {th('page', 'Page')}
              {th('bucket', 'Route')}
              {th('char_count', 'Chars')}
              {th('text_coverage', 'Text cov')}
              {th('image_coverage', 'Image cov')}
              <th className="px-3 py-2 text-left font-medium">Garble</th>
              <th className="px-3 py-2 text-left font-medium">Alnum</th>
              <th className="px-3 py-2 text-left font-medium">Tables</th>
              {th('fragments', 'Fragments')}
              {th('min_confidence', 'Min conf')}
              <th className="px-3 py-2 text-left font-medium">Reason</th>
              <th className="px-3 py-2 text-left font-medium">Reviewed</th>
            </tr>
          </thead>
          <tbody className="mono">
            {shown.map((r) => (
              <tr
                key={r.page}
                tabIndex={0}
                onClick={() => {
                  nav(inspectorUrl(runId, r.page), { replace: true });
                  onClose();
                }}
                onKeyDown={(e) => e.key === 'Enter' && nav(inspectorUrl(runId, r.page), { replace: true })}
                className="cursor-pointer border-t border-hair hover:bg-brand-50"
              >
                <td className="px-3 py-2">{r.page}</td>
                <td className="px-3 py-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2 py-0.5 text-xs text-ink">
                    <span className={clsx('h-1.5 w-1.5 rounded-full', BUCKET[r.bucket]?.dot ?? 'bg-ink-300')} aria-hidden />
                    <span>{BUCKET[r.bucket]?.label ?? r.bucket}</span>
                  </span>
                </td>
                <td className="px-3 py-2">{r.signals.char_count}</td>
                <td className="px-3 py-2">{r.signals.text_coverage.toFixed(3)}</td>
                <td className="px-3 py-2">{r.signals.image_coverage.toFixed(3)}</td>
                <td className="px-3 py-2">{r.signals.garble_ratio.toFixed(3)}</td>
                <td className="px-3 py-2">{r.signals.alnum_ratio.toFixed(3)}</td>
                <td className="px-3 py-2">{r.signals.native_table_count}</td>
                <td className="px-3 py-2">{r.fragments}</td>
                <td className="px-3 py-2">{r.min_confidence?.toFixed(4) ?? '—'}</td>
                <td className="max-w-[220px] truncate px-3 py-2 text-ink-2">{humanLabel(r.reason).label}</td>
                <td className="px-3 py-2">{r.reviewed ? '✓' : ''}</td>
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
  const audit = useAuditS(id);
  const ready = !!table.data?.rows.some((r) => r.page === n);
  const detail = usePageDetail(id, n, ready);
  const pageWait = useWait(table.isLoading || detail.isLoading);
  const reviews = useReviews(id);
  const { can } = useAuth();
  const [drawer, setDrawer] = useState(false);
  const total = run.data?.pages ?? table.data?.total ?? 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') return;
      if (e.key === 'ArrowRight' && n < total) nav(inspectorUrl(id, n + 1), { replace: true });
      if (e.key === 'ArrowLeft' && n > 1) nav(inspectorUrl(id, n - 1), { replace: true });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [n, total, id, nav]);

  if (run.isError) {
    return (
      <Scene>
        <div className="mx-auto max-w-lg py-16">
          <Empty
            title="Run not found"
            action={<Btn kind="primary" onClick={() => nav(commandCenterUrl())}>Back to home</Btn>}
          />
        </div>
      </Scene>
    );
  }

  const rows = table.data?.rows ?? [];

  return (
    <Scene>
      <div className="relative mx-auto flex max-w-[1600px] flex-col gap-4">
        <RunHeader
          runId={id}
          run={run.data}
          auditEvents={audit.data?.event_count ?? null}
          auditVerified={audit.data?.verified}
          pageSubtitle={`Page ${n} of ${total || '—'}`}
          mode="inspector"
        />

        <div className="flex items-center justify-between gap-4">
          {total > 0 ? <ThumbnailStrip rows={rows} runId={id} current={n} total={total} /> : <div />}
          <Btn size="sm" kind="solid" icon={ChevronUp} onClick={() => setDrawer(true)} disabled={!rows.length}>
            All pages
          </Btn>
        </div>

        <div className="grid grid-cols-[400px_minmax(0,1fr)] items-start gap-4">
          {detail.data ? (
            <MetricsPanel
              d={detail.data}
              reviewing={reviews.set.isPending}
              onReview={!can('mark_page_reviewed') ? undefined : (v) => reviews.set.mutate({ page: n, reviewed: v }, { onSuccess: () => void detail.refetch() })}
            />
          ) : detail.isError ? (
            <Failure message={detail.error.message} onRetry={() => void detail.refetch()} />
          ) : (
            <Skel className="h-full" />
          )}
          {pageWait ? <Loading wait={pageWait} label={`Loading page ${n}`} /> : detail.data && <PageViewer d={detail.data} runId={id} />}
        </div>

        <AnimatePresence>{drawer && <AllPagesDrawer rows={rows} runId={id} onClose={() => setDrawer(false)} />}</AnimatePresence>
      </div>
    </Scene>
  );
}
