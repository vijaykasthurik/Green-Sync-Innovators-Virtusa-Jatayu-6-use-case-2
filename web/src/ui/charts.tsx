// One visual language: gradient strokes on white, thin gridlines, hover readouts, tabular mono values.
import { Pie } from '@visx/shape';
import { scaleLinear } from '@visx/scale';
import clsx from 'clsx';
import { useId, useState } from 'react';
import { PALETTE } from '@/theme/palette';
import { Tip } from './kit';

function Grad({ id, vertical, w = 300, h = 120 }: { id: string; vertical?: boolean; w?: number; h?: number }) {
  return (
    <defs>
      <linearGradient id={id} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2={vertical ? 0 : w} y2={vertical ? h : 0}>
        {PALETTE.gradientStops.map((s) => (
          <stop key={s.offset} offset={s.offset} stopColor={s.color} />
        ))}
      </linearGradient>
    </defs>
  );
}

// ------------------------------------------------------------------ sparkline

export function Sparkline({ values, labels, w = 220, h = 56 }: { values: (number | null)[]; labels?: string[]; w?: number; h?: number }) {
  const id = useId().replace(/:/g, '');
  const [hover, setHover] = useState<number | null>(null);
  const pts = values.map((v, i) => ({ v, i })).filter((p): p is { v: number; i: number } => p.v !== null);
  if (pts.length < 2) return <div className="text-xs italic text-ink-3" style={{ width: w }}>{pts.length ? 'one run so far — no trend yet' : 'no completed runs yet'}</div>;
  const x = scaleLinear({ domain: [0, values.length - 1], range: [4, w - 4] });
  const max = Math.max(...pts.map((p) => p.v));
  const y = scaleLinear({ domain: [0, max || 1], range: [h - 6, 6] });
  const d = pts.map((p, k) => `${k ? 'L' : 'M'}${x(p.i)},${y(p.v)}`).join(' ');
  const hp = hover !== null ? pts.find((p) => p.i === hover) : undefined;
  return (
    <div className="relative" style={{ width: w, height: h }}>
      <svg width={w} height={h} role="img" aria-label={`Trend over ${pts.length} runs`} onMouseLeave={() => setHover(null)}>
        <Grad id={id} w={w} h={h} />
        <path d={`${d} L${x(pts[pts.length - 1]?.i ?? 0)},${h} L${x(pts[0]?.i ?? 0)},${h} Z`} fill={`url(#${id})`} opacity={0.08} />
        <path d={d} fill="none" stroke={`url(#${id})`} strokeWidth={2} strokeLinecap="round" />
        {pts.map((p) => (
          <circle key={p.i} cx={x(p.i)} cy={y(p.v)} r={hover === p.i ? 4 : 2.5} fill={PALETTE.surface} stroke={PALETTE.charts.pointStroke} strokeWidth={1.5} onMouseEnter={() => setHover(p.i)} />
        ))}
        {pts.map((p) => (
          <rect key={`h${p.i}`} x={x(p.i) - 8} y={0} width={16} height={h} fill="transparent" onMouseEnter={() => setHover(p.i)} />
        ))}
      </svg>
      {hp && (
        <div className="mono pointer-events-none absolute -top-7 whitespace-nowrap rounded-md bg-ink px-2 py-0.5 text-[11px] text-white" style={{ left: Math.min(w - 90, Math.max(0, x(hp.i) - 40)) }}>
          {hp.v} · {labels?.[hp.i] ?? `run ${hp.i + 1}`}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ waterfall

export function Waterfall({ spans, total }: { spans: { stage: string; start_s: number; end_s: number | null; status: string }[]; total: number | null }) {
  const id = useId().replace(/:/g, '');
  if (!spans.length) return <Missing />;
  const end = total ?? Math.max(...spans.map((s) => s.end_s ?? s.start_s));
  const x = scaleLinear({ domain: [0, end || 1], range: [0, 100] });
  return (
    <div className="flex h-full flex-col justify-center gap-2">
      <svg width="0" height="0" aria-hidden><Grad id={id} /></svg>
      {spans.map((s) => {
        const e = s.end_s ?? end;
        return (
          <Tip key={s.stage} content={<span className="mono">{s.stage}: {s.start_s.toFixed(1)}s → {s.end_s !== null ? `${s.end_s.toFixed(1)}s` : 'running'} ({(e - s.start_s).toFixed(1)}s, {s.status})</span>}>
            <div tabIndex={0} className="grid grid-cols-[76px_1fr_52px] items-center gap-2 text-xs">
              <span className="mono truncate text-ink-2">{s.stage}</span>
              <div className="relative h-2.5 rounded-full bg-mist">
                <div className={clsx('absolute h-full rounded-full', s.status === 'failed' ? 'bg-bad' : s.status === 'skipped' ? 'border border-dashed border-idle bg-transparent' : 'grad-fill')} style={{ left: `${x(s.start_s)}%`, width: `${Math.max(0.8, x(e) - x(s.start_s))}%` }} />
              </div>
              <span className="mono text-right text-ink">{(e - s.start_s).toFixed(1)}s</span>
            </div>
          </Tip>
        );
      })}
    </div>
  );
}

// ------------------------------------------------------------------ donut

export function Donut({ parts, size = 132, center }: { parts: { label: string; value: number; color: string; dashed?: boolean }[]; size?: number; center?: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  const [hover, setHover] = useState<string | null>(null);
  if (!total) return <Missing />;
  const r = size / 2;
  return (
    <div className="flex w-full flex-wrap items-center justify-center gap-x-5 gap-y-3">
      <svg width={size} height={size} role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(', ')}>
        <g transform={`translate(${r},${r})`}>
          <Pie data={parts.filter((p) => p.value > 0)} pieValue={(d) => d.value} outerRadius={r - 2} innerRadius={r - 16} padAngle={0.03} cornerRadius={3}>
            {(pie) =>
              pie.arcs.map((a) => (
                <path key={a.data.label} d={pie.path(a) ?? ''} fill={a.data.color} opacity={hover && hover !== a.data.label ? 0.35 : 1} stroke={PALETTE.surface} strokeWidth={2} onMouseEnter={() => setHover(a.data.label)} onMouseLeave={() => setHover(null)} />
              ))
            }
          </Pie>
          <text textAnchor="middle" dy="0.35em" className="mono fill-ink text-[18px] font-light">{hover ? parts.find((p) => p.label === hover)?.value : center ?? total}</text>
        </g>
      </svg>
      <ul className="space-y-1 text-xs">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-2" onMouseEnter={() => setHover(p.label)} onMouseLeave={() => setHover(null)}>
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} aria-hidden />
            <span className="mono text-ink-2">{p.label}</span>
            <span className="mono ml-auto pl-3 text-ink">{p.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ------------------------------------------------------------------ histogram

export function Histogram({ values, bins = 12, lo, hi = 1 }: { values: number[]; bins?: number; lo?: number; hi?: number }) {
  const id = useId().replace(/:/g, '');
  const [hover, setHover] = useState<number | null>(null);
  if (!values.length) return <Missing note="no OCR fragments in this run" />;
  const min = lo ?? Math.min(0.8, Math.floor(Math.min(...values) * 20) / 20);
  const width = (hi - min) / bins;
  const counts = Array.from({ length: bins }, (_, i) => values.filter((v) => v >= min + i * width && (i === bins - 1 ? v <= hi : v < min + (i + 1) * width)).length);
  const max = Math.max(...counts, 1);
  return (
    <div className="flex h-full flex-col">
      <svg viewBox={`0 0 ${bins * 10} 60`} preserveAspectRatio="none" className="h-full min-h-0 w-full flex-1" role="img" aria-label={`OCR confidence histogram of ${values.length} fragments`}>
        <Grad id={id} vertical w={bins * 10} h={60} />
        {[0.25, 0.5, 0.75].map((g) => <line key={g} x1={0} x2={bins * 10} y1={60 * g} y2={60 * g} stroke={PALETTE.charts.gridline} strokeWidth={0.3} />)}
        {counts.map((c, i) => (
          <rect key={i} x={i * 10 + 1} width={8} y={60 - (c / max) * 58} height={(c / max) * 58} rx={1.2} fill={`url(#${id})`} opacity={hover === null || hover === i ? 1 : 0.4} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
        ))}
      </svg>
      <div className="mono mt-1.5 flex justify-between text-[12px] text-ink-2">
        <span>{min.toFixed(2)}</span>
        <span>{hover !== null ? `${(min + hover * width).toFixed(3)}–${(min + (hover + 1) * width).toFixed(3)}: ${counts[hover]}` : `n=${values.length}`}</span>
        <span>{hi.toFixed(2)}</span>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ route strip

const ROUTE_STYLE: Record<string, string> = {
  digital: 'bg-ok',
  scanned: 'bg-transparent border border-dashed border-bad',
  mixed: 'bg-warn',
  empty: 'bg-mist border border-hair',
  unknown: 'bg-idle/30',
};

export function RouteStrip({ routes, onPick, interactive = true }: { routes: string[]; onPick?: (page: number) => void; interactive?: boolean }) {
  if (!routes.length) return <Missing />;
  return (
    <div className="flex h-full flex-col justify-center gap-2">
      <div className="flex flex-wrap gap-[3px]" role="group" aria-label="Page route per page">
        {routes.map((r, i) => (
          <Tip key={i} content={<span className="mono">p{i + 1}: {r === 'digital' ? 'TEXT_ONLY (native)' : r === 'scanned' ? 'OCR_NEEDED' : r === 'mixed' ? 'HYBRID' : r.toUpperCase()}</span>}>
            {interactive ? (
              <button type="button" onClick={() => onPick?.(i + 1)} aria-label={`Page ${i + 1}: ${r}`} className={clsx('h-6 min-w-[10px] flex-1 rounded-[3px] transition-transform hover:-translate-y-0.5', ROUTE_STYLE[r] ?? ROUTE_STYLE.unknown)} style={{ maxWidth: 28 }} />
            ) : (
              <span role="img" aria-label={`Page ${i + 1}: ${r}`} className={clsx('h-6 min-w-[10px] flex-1 rounded-[3px]', ROUTE_STYLE[r] ?? ROUTE_STYLE.unknown)} style={{ maxWidth: 28 }} />
            )}
          </Tip>
        ))}
      </div>
      <div className="mono mt-1.5 flex gap-4 text-[12px] text-ink-2">
        <span className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm bg-ok" />native</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm border border-dashed border-bad" />OCR</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm bg-warn" />mixed</span>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ trend (two series)

export function Trend({ points }: { points: { label: string; obligations: number | null; verified: number | null }[] }) {
  const id = useId().replace(/:/g, '');
  const [hover, setHover] = useState<number | null>(null);
  const ok = points.filter((p) => p.obligations !== null);
  if (ok.length < 2) return <Missing note={ok.length ? 'one completed run — trend needs two' : 'no completed runs'} />;
  const W = 300;
  const H = 110;
  const x = scaleLinear({ domain: [0, ok.length - 1], range: [6, W - 6] });
  const y = scaleLinear({ domain: [0, Math.max(...ok.map((p) => p.obligations ?? 0), 1)], range: [H - 8, 8] });
  const line = (k: 'obligations' | 'verified') => ok.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(p[k] ?? 0)}`).join(' ');
  return (
    <div className="flex h-full flex-col">
      <svg viewBox={`0 0 ${W} ${H}`} className="min-h-0 w-full flex-1" role="img" aria-label="Obligations and verified across runs" onMouseLeave={() => setHover(null)}>
        <Grad id={id} w={W} h={H} />
        {[0.25, 0.5, 0.75].map((g) => <line key={g} x1={0} x2={W} y1={H * g} y2={H * g} stroke={PALETTE.charts.gridline} strokeWidth={0.6} />)}
        <path d={line('obligations')} fill="none" stroke={`url(#${id})`} strokeWidth={2} />
        <path d={line('verified')} fill="none" stroke={PALETTE.charts.verifiedLine} strokeWidth={1.5} strokeDasharray="4 3" />
        {ok.map((_, i) => <rect key={i} x={x(i) - 8} y={0} width={16} height={H} fill="transparent" onMouseEnter={() => setHover(i)} />)}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={0} y2={H} stroke={PALETTE.charts.hoverLine} strokeOpacity={0.2} />}
      </svg>
      <div className="mono mt-1.5 flex items-center gap-4 text-[12px] text-ink-2">
        <span className="flex items-center gap-1.5"><span className="grad-fill h-0.5 w-4" />obligations</span>
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dashed border-ok" />verified</span>
        {hover !== null && <span className="ml-auto truncate text-ink">{ok[hover]?.label}: {ok[hover]?.obligations} / {ok[hover]?.verified}</span>}
      </div>
    </div>
  );
}

export function Missing({ note }: { note?: string }) {
  return <div className="flex h-full items-center text-sm italic text-ink-3">{note ?? 'not reported by backend'}</div>;
}
