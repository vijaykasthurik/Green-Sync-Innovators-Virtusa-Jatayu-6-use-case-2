// The product's one way of drawing work: nodes joined by branches. The live run, a dispute, the three
// comparisons and a rule's life are all drawn with it. It shows only what it is given: a step that
// has not run, one that ran and found nothing, and one that failed never look the same.
import { Link } from 'react-router-dom';
import clsx from 'clsx';
import { Check, Circle, CircleSlash, HelpCircle, Loader2, Minus, X, type LucideIcon } from 'lucide-react';
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { PALETTE } from '@/theme/palette';

export type BranchState = 'waiting' | 'working' | 'done' | 'empty' | 'differs' | 'failed' | 'skipped' | 'not-recorded';

function NotEqual({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2.25} strokeLinecap="round" aria-hidden>
      <path d="M5 9h14M5 15h14M16 5 8 19" />
    </svg>
  );
}

/** How each state looks and what it is called. The word is always on screen: colour never says it alone. */
export const BRANCH_STATE: Record<BranchState, { word: string; Icon: LucideIcon | typeof NotEqual; box: string; mark: string }> = {
  waiting: {
    word: 'Not run yet',
    Icon: Circle,
    box: 'border-dashed border-slate-300 bg-gradient-to-br from-[#F8FAFC] to-[#EFF4FA] shadow-[0_1px_2px_rgba(15,23,42,0.04)]',
    mark: 'text-slate-400',
  },
  working: {
    word: 'Working',
    Icon: Loader2,
    box: 'border-pine bg-gradient-to-br from-white via-[#F3F7FB] to-[#EDF3F0] ring-2 ring-pine/15 shadow-[0_6px_16px_-6px_rgba(31,46,74,0.26)]',
    mark: 'text-pine',
  },
  done: {
    word: 'Done',
    Icon: Check,
    box: 'border-emerald-300/90 bg-gradient-to-br from-white to-[#ECF7F1] shadow-[0_3px_10px_-4px_rgba(27,107,69,0.2)]',
    mark: 'text-compliant-fg',
  },
  empty: {
    word: 'Ran, found nothing',
    Icon: Minus,
    box: 'border-slate-300 bg-gradient-to-br from-white to-slate-50 shadow-sm',
    mark: 'text-slate-400',
  },
  differs: {
    word: 'Differs',
    Icon: NotEqual,
    box: 'border-amber-300 bg-gradient-to-br from-[#FFFDF7] to-[#FDF3DF] shadow-[0_3px_10px_-4px_rgba(138,90,5,0.2)]',
    mark: 'text-pending-fg',
  },
  failed: {
    word: 'Failed',
    Icon: X,
    box: 'border-rose-300 bg-gradient-to-br from-[#FFFDFD] to-[#FDECEC] ring-1 ring-rose-200/80 shadow-[0_4px_12px_-4px_rgba(163,45,45,0.2)]',
    mark: 'text-action-fg',
  },
  skipped: {
    word: 'Skipped',
    Icon: CircleSlash,
    box: 'border-dashed border-slate-200 bg-slate-100/75 opacity-80',
    mark: 'text-slate-400',
  },
  'not-recorded': {
    word: 'Not recorded',
    Icon: HelpCircle,
    box: 'border-dotted border-indigo-200 bg-indigo-50/45',
    mark: 'text-indigo-400',
  },
};

export function BranchMark({ state, className = 'h-4 w-4' }: { state: BranchState; className?: string }) {
  const { Icon, mark } = BRANCH_STATE[state];
  return <Icon className={clsx('shrink-0', className, mark, state === 'working' && 'motion-safe:animate-spin')} strokeWidth={2.25} aria-hidden />;
}

export type EdgeTone = 'plain' | 'differs' | 'failed' | 'not-run';

/** The line between two nodes. A line nothing has passed along yet is dashed. */
export function edgeLine(tone: EdgeTone): { stroke: string; dash?: string } {
  if (tone === 'differs') return { stroke: PALETTE.review };
  if (tone === 'failed') return { stroke: PALETTE.danger };
  if (tone === 'not-run') return { stroke: '#94A3B8', dash: '5 5' };
  return { stroke: PALETTE.pine };
}

/** A curve that leaves one node and enters the next head-on. */
export function branchPath(x0: number, y0: number, x1: number, y1: number, down = false): string {
  if (down) {
    const my = (y0 + y1) / 2;
    return `M${x0},${y0} C${x0},${my} ${x1},${my} ${x1},${y1}`;
  }
  const mx = (x0 + x1) / 2;
  return `M${x0},${y0} C${mx},${y0} ${mx},${y1} ${x1},${y1}`;
}

/** What a step was given, what came out, and how long it took. */
export interface StepFacts {
  received?: string | null;
  produced?: string | null;
  took?: string | null;
}

/** The screen that already shows a step in full. */
export interface StepLink {
  to: string;
  label: string;
}

export function Facts({ facts, link }: { facts?: StepFacts; link?: StepLink }) {
  const rows = facts
    ? ([['Received', facts.received], ['Produced', facts.produced], ['Time', facts.took]] as const).filter(([, v]) => v)
    : [];
  return (
    <>
      {rows.length > 0 && (
        <dl data-step-facts="true" className="mb-3 grid grid-cols-[88px_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-ink-2">{k}</dt>
              <dd className="break-words text-ink">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {link && (
        <p className="mb-3 text-sm">
          <Link to={link.to} className="font-medium text-ink underline underline-offset-4 hover:text-pine">
            {link.label}
          </Link>
        </p>
      )}
    </>
  );
}

export interface BranchNode {
  id: string;
  label: string;
  state: BranchState;
  /** What it produced, in a few words. Left out: the state's own word is shown. */
  sub?: string | null;
  /** How far along the work it is, from 0. */
  col: number;
  /** Which strand it is on, from 0. A half puts it between two strands. */
  row: number;
  /** Shown when a person opens the node. A node without it cannot be opened. */
  detail?: ReactNode;
  facts?: StepFacts;
  link?: StepLink;
  /** The work stands here now. */
  here?: boolean;
  /** Optional agent hue accent (used only in the run view). */
  accent?: string;
  /** Replaces the name read out, where a longer one is clearer. */
  name?: string;
}

export interface BranchEdge {
  from: string;
  to: string;
  /** Left out: worked out from the two nodes. */
  tone?: EdgeTone;
}

const REACHED: BranchState[] = ['working', 'done', 'empty', 'differs', 'failed'];

function toneOf(from: BranchNode, to: BranchNode): EdgeTone {
  if (!REACHED.includes(from.state) || !REACHED.includes(to.state)) return 'not-run';
  if (to.state === 'failed') return 'failed';
  if (to.state === 'differs') return 'differs';
  return 'plain';
}

const SIZE = {
  full: { h: 62, across: 168, gapAlong: 40, gapStrand: 18, maxW: 230 },
  compact: { h: 46, across: 112, gapAlong: 36, gapStrand: 14, maxW: 210 },
};

export function Branches({
  label,
  nodes,
  edges,
  size = 'full',
  direction = 'auto',
  picked,
  onPick,
  canPick,
  extras,
  className,
}: {
  /** What the drawing shows, for someone who cannot see it. */
  label: string;
  nodes: BranchNode[];
  edges: BranchEdge[];
  size?: keyof typeof SIZE;
  /** auto: left to right where there is room, otherwise top to bottom. */
  direction?: 'auto' | 'down';
  /** Set these when the detail is shown somewhere else on the screen. */
  picked?: string | null;
  onPick?: (id: string) => void;
  canPick?: (id: string) => boolean;
  /** Extra marks drawn on the edge into a node. */
  extras?: (edge: BranchEdge, path: string) => ReactNode;
  className?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(960);
  const [own, setOwn] = useState<string | null>(null);
  const detailId = useId();
  const outside = onPick !== undefined;
  const open = outside ? (picked ?? null) : own;

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => el.clientWidth && setWidth(el.clientWidth);
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // The opened node can disappear when the data changes.
  const shown = nodes.find((n) => n.id === open);
  useEffect(() => {
    if (own && !shown) setOwn(null);
  }, [own, shown]);

  const s = SIZE[size];
  const cols = Math.max(0, ...nodes.map((n) => n.col)) + 1;
  const rows = Math.max(0, ...nodes.map((n) => n.row)) + 1;
  const down = direction === 'down' || width / cols < s.across;
  const cell = down ? width / rows : width / cols;
  const w = Math.max(64, Math.min(s.maxW, cell - (down ? s.gapStrand : s.gapAlong)));
  const step = s.h + (down ? s.gapAlong : s.gapStrand);
  const at = new Map(
    nodes.map((n) => [
      n.id,
      down
        ? { x: n.row * cell + (cell - w) / 2, y: n.col * step }
        : { x: n.col * cell + (cell - w) / 2, y: n.row * step },
    ]),
  );
  const height = (down ? cols : rows) * step - (step - s.h);
  const byId = new Map(nodes.map((n) => [n.id, n]));

  return (
    <div className={className}>
      <div ref={box} role="group" aria-label={label} data-branches={size} data-direction={down ? 'down' : 'across'} className="relative" style={{ height }}>
        <svg width={width} height={height} className="absolute inset-0 overflow-visible" aria-hidden>
          {edges.map((e) => {
            const a = at.get(e.from);
            const b = at.get(e.to);
            const from = byId.get(e.from);
            const to = byId.get(e.to);
            if (!a || !b || !from || !to) return null;
            const d = down
              ? branchPath(a.x + w / 2, a.y + s.h, b.x + w / 2, b.y, true)
              : branchPath(a.x + w, a.y + s.h / 2, b.x, b.y + s.h / 2);
            const line = edgeLine(e.tone ?? toneOf(from, to));
            return (
              <g key={`${e.from}-${e.to}`}>
                {!line.dash && (
                  <path
                    d={d}
                    fill="none"
                    stroke={line.stroke}
                    strokeWidth={5}
                    strokeLinecap="round"
                    className="opacity-10"
                  />
                )}
                <path
                  data-branch-edge={`${e.from}-${e.to}`}
                  d={d}
                  fill="none"
                  stroke={line.stroke}
                  strokeWidth={line.dash ? 1.5 : 1.75}
                  strokeDasharray={line.dash}
                  className={line.dash ? 'branch-line-flow-slow opacity-75' : undefined}
                />
                {!line.dash && (
                  <path
                    d={d}
                    fill="none"
                    stroke={line.stroke === PALETTE.pine ? PALETTE.success : line.stroke}
                    strokeWidth={2.25}
                    strokeDasharray="6 10"
                    strokeLinecap="round"
                    className="branch-line-flow opacity-65"
                  />
                )}
              </g>
            );
          })}
          {extras && edges.map((e) => {
            const a = at.get(e.from);
            const b = at.get(e.to);
            if (!a || !b) return null;
            const d = down
              ? branchPath(a.x + w / 2, a.y + s.h, b.x + w / 2, b.y, true)
              : branchPath(a.x + w, a.y + s.h / 2, b.x, b.y + s.h / 2);
            return <g key={`x-${e.from}-${e.to}`}>{extras(e, d)}</g>;
          })}
        </svg>
        {nodes.map((n) => {
          const p = at.get(n.id) ?? { x: 0, y: 0 };
          const look = BRANCH_STATE[n.state];
          const pickable = outside ? (canPick?.(n.id) ?? true) : n.detail !== undefined || n.facts !== undefined;
          const sub = n.sub ?? look.word;
          const body = (
            <>
              <BranchMark state={n.state} className={size === 'full' ? 'h-4 w-4' : 'h-3.5 w-3.5'} />
              <span className="min-w-0 flex-1">
                <span className={clsx('block truncate font-medium text-ink', size === 'full' ? 'text-sm' : 'text-xs')}>{n.label}</span>
                <span className="block truncate text-xs text-ink-2">{sub}</span>
              </span>
              {n.here && <span className="absolute -top-2.5 right-2 rounded-pill bg-yellow px-2 text-[11px] font-medium leading-5 text-ink">Now</span>}
            </>
          );
          const shared = {
            'data-branch-node': n.id,
            'data-state': n.state,
            style: {
              left: p.x,
              top: p.y,
              width: w,
              height: s.h,
              ...(n.accent ? { borderLeftWidth: 3, borderLeftColor: n.accent } : {}),
            },
            title: `${n.label}: ${sub}`,
          };
          const skin = clsx('absolute flex items-center rounded-[11px] border text-left transition-all duration-150', size === 'full' ? 'gap-2.5 px-3' : 'gap-2 px-2.5', look.box);
          if (!pickable && !outside) {
            return (
              <div key={n.id} {...shared} className={skin} aria-current={n.here ? 'step' : undefined}>
                {body}
              </div>
            );
          }
          return (
            <button
              key={n.id}
              type="button"
              {...shared}
              disabled={!pickable}
              aria-label={n.name ?? `${n.label}: ${look.word}${n.sub ? `, ${n.sub}` : ''}`}
              aria-current={n.here || (outside && open === n.id) ? 'step' : undefined}
              aria-expanded={outside ? undefined : open === n.id}
              aria-controls={outside || open !== n.id ? undefined : detailId}
              onClick={() => (outside ? onPick(n.id) : setOwn(open === n.id ? null : n.id))}
              className={clsx(skin, 'transition-colors enabled:hover:border-pine', open === n.id && 'outline outline-2 outline-offset-1 outline-pine')}
            >
              {body}
            </button>
          );
        })}
      </div>
      {!outside && shown && (shown.detail !== undefined || shown.facts !== undefined) && (
        <section id={detailId} aria-label={shown.label} className="mt-4 rounded-card border border-foam bg-white p-5">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 className="flex items-center gap-2 font-sans text-sm font-medium">
              <BranchMark state={shown.state} />
              {shown.label}
              <span className="font-normal text-ink-2">{BRANCH_STATE[shown.state].word}</span>
            </h3>
            <button type="button" onClick={() => setOwn(null)} className="rounded-chip px-2 py-1 text-xs text-ink-2 underline underline-offset-2 hover:text-ink">
              Close
            </button>
          </div>
          <Facts facts={shown.facts} link={shown.link} />
          <div className="text-sm leading-relaxed text-ink">{shown.detail}</div>
        </section>
      )}
    </div>
  );
}
