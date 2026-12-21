import * as Popover from '@radix-ui/react-popover';
import clsx from 'clsx';
import { AnimatePresence, motion } from 'framer-motion';
import { ArrowUpRight, Check, Clock, X } from 'lucide-react';
import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { keys, useCancel, useRun } from '@/api/queries';
import { useMetrics } from '@/api/studio';
import type { SlotStat, UiEvent } from '@/api/types';
import { useRunEvents } from '@/api/useRunEvents';
import { useReducedMotionPref } from '@/lib/env';
import { fmtClock, fmtTime } from '@/lib/format';
import { EASE } from '@/lib/motion';
import { renderThumbs } from '@/lib/pdfThumbs';
import { STAGES, type LiveState, type RoleKey, type StageKey } from '@/lib/runState';
import { Scene } from '@/shell/Shell';
import { useSpace } from '@/three/SpaceContext';
import { Btn, Chip, Failure, Glass, Label, Mono, NOT_REPORTED, Roll } from '@/ui/kit';

// ------------------------------------------------------------------ graph model

type NodeKey = 'ta' | 'a1' | 'a2' | 'c3' | 'a3' | 'a4' | 'a5' | 'eng' | 'mid' | 'int' | 'c6';
interface NodeDef {
  k: NodeKey;
  x: number;
  y: number;
  slot: string;
  role: string;
  desc: string;
  roles: RoleKey[];
  stage?: StageKey;
  llm?: string; // llm_records slot
}
const W = 1040;
const H = 460;
export const NODES: NodeDef[] = [
  { k: 'ta', x: 80, y: 230, slot: 'track_a', role: 'Document intelligence', desc: 'measure → route → OCR → merge → segment', roles: ['reader'], stage: 'read' },
  { k: 'a1', x: 255, y: 135, slot: 'a1', role: 'Extractor', desc: 'lists obligations with exact quotes', roles: ['first'], stage: 'find', llm: 'a1' },
  { k: 'a2', x: 255, y: 325, slot: 'a2', role: 'Blind Verifier', desc: 'extracts independently, never sees a1', roles: ['second'], stage: 'check', llm: 'a2' },
  { k: 'c3', x: 430, y: 230, slot: 'C3', role: 'Comparator · coverage', desc: 'compares a1/a2; flags uncovered clauses', roles: ['gap'], stage: 'readers' },
  { k: 'a3', x: 595, y: 125, slot: 'a3', role: 'Advocate', desc: 'argues the obligation applies', roles: ['advocate'], llm: 'a3' },
  { k: 'a4', x: 595, y: 335, slot: 'a4', role: 'Challenger', desc: 'argues it may not apply', roles: ['challenger'], llm: 'a4' },
  { k: 'a5', x: 740, y: 230, slot: 'a5', role: 'Adjudicator', desc: 'weighs both sides; ruling + confidence', roles: ['judge'], llm: 'a5' },
  { k: 'eng', x: 870, y: 230, slot: 'C2·C4·C5', role: 'Comparison engine', desc: 'double-read · applicability · structural diff', roles: ['applicability', 'compare'], stage: 'compare' },
  { k: 'mid', x: 870, y: 70, slot: 'mid', role: 'Gap Analyst (A6)', desc: 'drafts change intents from C5 diffs', roles: ['drafter'], llm: 'mid' },
  { k: 'int', x: 975, y: 160, slot: 'intents', role: 'Change intents', desc: 'executable=false · human approval', roles: [], stage: 'changes' },
  { k: 'c6', x: 975, y: 385, slot: 'C6', role: 'Audit chain', desc: 'SHA-256 hash-chained log', roles: ['audit'] },
];
const BY = Object.fromEntries(NODES.map((n) => [n.k, n])) as Record<NodeKey, NodeDef>;
const EDGES: [NodeKey, NodeKey, string?][] = [
  ['ta', 'a1'], ['ta', 'a2'], ['a1', 'c3', 'C1'], ['a2', 'c3', 'C1'], ['c3', 'a3'], ['c3', 'a4'], ['a3', 'a5'], ['a4', 'a5'],
  ['a5', 'eng'], ['c3', 'eng'], ['eng', 'mid'], ['mid', 'int'], ['eng', 'int'], ['int', 'c6'],
];

type NState = 'idle' | 'active' | 'done' | 'failed' | 'skipped';

export function nodeState(n: NodeDef, s: LiveState): { st: NState; reason?: string } {
  if (n.stage && s.stages[n.stage].status === 'failed') return { st: 'failed', reason: s.stages[n.stage].reason ?? undefined };
  if (n.stage && s.stages[n.stage].status === 'skipped') return { st: 'skipped', reason: s.stages[n.stage].reason ?? undefined };
  if (n.k === 'int') return { st: s.changes.length ? (s.analysisDone ? 'done' : 'active') : s.analysisDone ? 'skipped' : 'idle', reason: s.analysisDone && !s.changes.length ? 'no change intents drafted' : undefined };
  if ((n.k === 'a3' || n.k === 'a4') && s.analysisDone && !s.debates.length) return { st: 'skipped', reason: 'no disputed obligations' };
  const states = n.roles.map((r) => s.roles[r].state);
  if (states.includes('failed')) return { st: 'failed' };
  if (states.includes('working')) return { st: 'active' };
  if (n.stage && s.stages[n.stage].status === 'active') return { st: 'active' };
  if (states.includes('done') || (n.stage && s.stages[n.stage].status === 'done')) return { st: 'done' };
  return { st: 'idle' };
}

/** Real event -> edges a particle travels along (only for events received live). */
export function particlesFor(e: UiEvent): { from: NodeKey; to: NodeKey; tone: 'g' | 'amber' | 'red' }[] {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  switch (e.kind) {
    case 'find_started': return [{ from: 'ta', to: 'a1', tone: 'g' }];
    case 'first_reader_done': return [{ from: 'ta', to: 'a2', tone: 'g' }];
    case 'quote_checked': return [{ from: d.reader === 'second' ? 'a2' : 'a1', to: 'c3', tone: d.found === false ? 'red' : 'g' }];
    case 'debate_requested': return [{ from: 'c3', to: 'a3', tone: 'amber' }, { from: 'c3', to: 'a4', tone: 'amber' }];
    case 'advocate_done': return [{ from: 'a3', to: 'a5', tone: 'amber' }];
    case 'challenger_done': return [{ from: 'a4', to: 'a5', tone: 'amber' }];
    case 'ruling': return [{ from: 'a5', to: 'eng', tone: 'g' }];
    case 'applicability': return [{ from: 'c3', to: 'eng', tone: 'g' }];
    case 'compared': return [{ from: 'eng', to: 'mid', tone: 'g' }];
    case 'change_drafted': return Number(d.count ?? 0) > 0 ? [{ from: 'mid', to: 'int', tone: 'g' }] : [];
    case 'analysis_done': return [{ from: 'int', to: 'c6', tone: 'g' }];
    default: return [];
  }
}

// ------------------------------------------------------------------ node card

const NodeCard = memo(function NodeCard({ n, st, reason, clause, msg, slot, done }: { n: NodeDef; st: NState; reason?: string; clause?: string | null; msg?: string; slot?: SlotStat; done: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          onMouseEnter={() => setOpen(true)}
          onMouseLeave={() => setOpen(false)}
          aria-label={`${n.slot} ${n.role}: ${st}`}
          className="absolute -translate-x-1/2 -translate-y-1/2 outline-none"
          style={{ left: `${(n.x / W) * 100}%`, top: `${(n.y / H) * 100}%` }}
        >
          <span
            className={clsx(
              'relative flex min-w-[112px] flex-col items-center rounded-card border bg-white/85 px-3 py-2 shadow-card backdrop-blur-md transition-colors duration-300',
              st === 'idle' && 'border-hair text-ink-3',
              st === 'active' && 'grad-border breathe text-ink',
              st === 'done' && 'border-[#A7F3D0] text-ink',
              st === 'failed' && 'border-bad text-[#B91C1C]',
              st === 'skipped' && 'border-dashed border-idle text-ink-3',
            )}
          >
            <span className="mono text-sm font-medium">{n.slot}</span>
            <span className="text-[11px] leading-tight">{n.role}</span>
            {st === 'done' && <Check className="absolute -right-1.5 -top-1.5 h-4 w-4 rounded-full bg-ok p-0.5 text-white" strokeWidth={3} aria-hidden />}
            {st === 'failed' && <X className="absolute -right-1.5 -top-1.5 h-4 w-4 rounded-full bg-bad p-0.5 text-white" strokeWidth={3} aria-hidden />}
          </span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content side="bottom" sideOffset={10} className="glass z-[60] w-[300px] rounded-card p-4" onOpenAutoFocus={(e) => e.preventDefault()}>
          <div className="flex items-baseline justify-between"><Mono className="text-base">{n.slot}</Mono><span className="text-sm text-ink-2">{n.role}</span></div>
          <p className="mt-1 text-sm text-ink-2">{n.desc}</p>
          <dl className="mono mt-3 grid grid-cols-[110px_1fr] gap-y-1 text-xs">
            <dt className="text-ink-3">state</dt><dd>{st}{reason ? ` — ${reason}` : ''}</dd>
            <dt className="text-ink-3">clause</dt><dd className="truncate">{clause ?? '—'}</dd>
            <dt className="text-ink-3">last event</dt><dd className="truncate" title={msg}>{msg ?? '—'}</dd>
            {n.llm && (slot ? (
              <>
                <dt className="text-ink-3">calls</dt><dd>{slot.calls} ({slot.live_calls} live, {slot.cache_hits} cache)</dd>
                <dt className="text-ink-3">median latency</dt><dd>{slot.median_latency_ms != null ? `${slot.median_latency_ms} ms` : '—'}</dd>
                <dt className="text-ink-3">p95 latency</dt><dd>{slot.p95_latency_ms != null ? `${slot.p95_latency_ms} ms` : '—'}</dd>
                <dt className="text-ink-3">tokens</dt><dd>{slot.tokens ?? NOT_REPORTED}</dd>
                <dt className="text-ink-3">429 / fallback</dt><dd>{slot.http_429_retries} / {slot.fallbacks}</dd>
                {slot.model_id && <><dt className="text-ink-3">model</dt><dd className="truncate">{slot.model_id}</dd></>}
              </>
            ) : (
              <><dt className="text-ink-3">calls</dt><dd className="italic text-ink-3">{done ? NOT_REPORTED : 'reported at run end'}</dd></>
            ))}
          </dl>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
});

// ------------------------------------------------------------------ graph

interface Particle { id: string; from: NodeKey; to: NodeKey; tone: 'g' | 'amber' | 'red' }

function Graph({ state, events, slots, pulse }: { state: LiveState; events: UiEvent[]; slots: SlotStat[]; pulse: number }) {
  const reduce = useReducedMotionPref();
  const [particles, setParticles] = useState<Particle[]>([]);
  const seen = useRef(0);
  useEffect(() => {
    if (reduce) return;
    const fresh = events.slice(seen.current);
    seen.current = events.length;
    const now = Date.now();
    const live = fresh.filter((e) => now - Date.parse(e.ts) < 8000).slice(-24); // real-time only, never replay storms
    const add = live.flatMap((e) => particlesFor(e).map((p, i) => ({ ...p, id: `${e.seq}-${i}` })));
    if (add.length) setParticles((ps) => [...ps, ...add].slice(-24));
  }, [events, reduce]);

  const last = useMemo(() => {
    const m: Partial<Record<RoleKey, UiEvent>> = {};
    for (const e of events) if (e.role) m[e.role as RoleKey] = e;
    return m;
  }, [events]);
  const slotBy = Object.fromEntries(slots.map((s) => [s.slot, s]));
  const st = Object.fromEntries(NODES.map((n) => [n.k, nodeState(n, state)])) as Record<NodeKey, { st: NState; reason?: string }>;
  const c1 = state.requirements.length;

  return (
    <div className="relative h-full w-full">
      <svg viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 h-full w-full" aria-hidden>
        <defs>
          <linearGradient id="edge" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2={W} y2="0">
            <stop offset="0%" stopColor="#4F46E5" /><stop offset="35%" stopColor="#7C3AED" /><stop offset="70%" stopColor="#DB2777" /><stop offset="100%" stopColor="#F59E0B" />
          </linearGradient>
        </defs>
        {EDGES.map(([a, b, gate]) => {
          const A = BY[a];
          const B = BY[b];
          const lit = st[b].st === 'done' || st[b].st === 'active' || (st[a].st === 'done' && st[b].st !== 'idle');
          const dashed = st[b].st === 'skipped';
          const mx = (A.x + B.x) / 2;
          const my = (A.y + B.y) / 2;
          return (
            <g key={`${a}-${b}`}>
              <line x1={A.x} y1={A.y} x2={B.x} y2={B.y} stroke={lit ? 'url(#edge)' : '#DCDDE3'} strokeWidth={lit ? 2 : 1.2} strokeDasharray={dashed ? '5 5' : undefined} opacity={lit ? 0.9 : 1} />
              {gate && (
                <g transform={`translate(${mx},${my})`}>
                  <rect x={-15} y={-10} width={30} height={20} rx={6} fill="#fff" stroke={c1 ? '#10B981' : '#DCDDE3'} />
                  <text textAnchor="middle" dy="0.35em" className="mono fill-ink text-[10px]">{gate}</text>
                </g>
              )}
            </g>
          );
        })}
        <AnimatePresence>
          {particles.map((p) => {
            const A = BY[p.from];
            const B = BY[p.to];
            const fill = p.tone === 'amber' ? '#F59E0B' : p.tone === 'red' ? '#EF4444' : '#7C3AED';
            return (
              <motion.g
                key={p.id}
                initial={{ x: A.x, y: A.y, opacity: 0 }}
                animate={{ x: B.x, y: B.y, opacity: [0, 1, 1, 0] }}
                transition={{ duration: 0.9, ease: EASE }}
                onAnimationComplete={() => setParticles((ps) => ps.filter((q) => q.id !== p.id))}
              >
                <circle r={9} fill={fill} opacity={0.18} />
                <circle r={4} fill={fill} />
              </motion.g>
            );
          })}
        </AnimatePresence>
        {pulse > 0 && !reduce && (
          <motion.rect key={pulse} x={0} y={0} width={W} height={H} fill="url(#edge)" initial={{ opacity: 0.18, x: -W }} animate={{ x: W, opacity: 0 }} transition={{ duration: 1.4, ease: EASE }} />
        )}
      </svg>
      {NODES.map((n) => {
        const ev = n.roles.map((r) => last[r]).filter(Boolean).sort((a, b) => (b?.seq ?? 0) - (a?.seq ?? 0))[0];
        return <NodeCard key={n.k} n={n} st={st[n.k].st} reason={st[n.k].reason} clause={ev?.clause} msg={ev?.message} slot={n.llm ? slotBy[n.llm] : undefined} done={state.phase.status === 'done'} />;
      })}
      <div className="mono pointer-events-none absolute bottom-1 left-[52%] -translate-x-1/2 text-[11px] text-ink-3">C6 sealed {state.sealed}</div>
    </div>
  );
}

// ------------------------------------------------------------------ HUD

function Ribbon({ s }: { s: LiveState }) {
  const items: Record<StageKey, string> = {
    read: s.totalPages ? `pages ${Math.min(s.pagesRead, s.totalPages)}/${s.totalPages}` : 'pages —',
    find: s.firstCount != null ? `a1 ${s.firstCount} obligations` : s.clauses != null ? `clauses —/${s.clauses}` : 'clauses —',
    check: s.secondCount != null ? `a2 ${s.secondCount}` : 'a2 —',
    readers: s.agreed != null ? `agreed ${s.agreed}` : 'C3 —',
    opinion: `debates ${s.debates.filter((d) => d.ruling).length}/${s.debates.length}`,
    compare: `C5 ${s.pairs.circular_rule.compared + s.pairs.circular_rule.notCompared}`,
    changes: `intents ${s.changes.reduce((a, c) => a + c.count, 0)}`,
  };
  return (
    <div className="flex items-stretch gap-1.5">
      {STAGES.map((k, i) => {
        const st = s.stages[k].status;
        return (
          <div key={k} className={clsx('flex-1 rounded-chip border px-3 py-2 transition-colors duration-300', st === 'active' ? 'grad-border' : st === 'done' ? 'border-[#A7F3D0] bg-white/70' : st === 'failed' ? 'border-bad bg-[#FEF2F2]' : st === 'skipped' ? 'border-dashed border-idle bg-white/40' : 'border-white/80 bg-white/40')} title={s.stages[k].reason ?? undefined}>
            <div className="flex items-center justify-between">
              <span className="label !text-[10px]">{i + 1} · {k}</span>
              {st === 'done' && <Check className="h-3 w-3 text-ok-ink" strokeWidth={2.5} aria-hidden />}
            </div>
            <div className="mono mt-0.5 truncate text-xs text-ink">{items[k]}</div>
          </div>
        );
      })}
    </div>
  );
}

const STAGE_FILTERS = ['all', 'run', ...STAGES] as const;

const ConsoleRow = memo(function ConsoleRow({ e }: { e: UiEvent }) {
  return (
    <div className="grid grid-cols-[34px_54px_1fr] gap-1.5">
      <span className="text-ink-3">{e.seq}</span>
      <span className="text-ink-3">{fmtTime(e.ts)}</span>
      <span className={clsx('truncate', e.status === 'failed' ? 'text-bad-ink' : e.status === 'warning' ? 'text-warn-ink' : 'text-ink')} title={`${String((e.detail as Record<string, unknown>)?.raw ?? '')} — ${e.message}`}>
        <span className="text-g2">{e.kind}</span>{e.clause ? <span className="text-ink-2"> {e.clause}</span> : null} {e.message}
      </span>
    </div>
  );
});

function Console({ events }: { events: UiEvent[] }) {
  const [f, setF] = useState<(typeof STAGE_FILTERS)[number]>('all');
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const filtered = f === 'all' ? events : events.filter((e) => e.stage === f);
  const total = filtered.length;
  const shown = filtered.slice(-150);
  useEffect(() => {
    if (ref.current && stick.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [shown.length]);
  return (
    <Glass className="flex h-full min-h-0 flex-col p-3 !bg-white/[.86] ![backdrop-filter:none]">
      <div className="mb-2 flex items-center justify-between px-1"><Label>Event console</Label><span className="mono text-[11px] text-ink-3">{events.length} events</span></div>
      <div className="mb-2 flex flex-wrap gap-1" role="group" aria-label="Filter by stage">
        {STAGE_FILTERS.map((k) => (
          <button key={k} type="button" aria-pressed={f === k} onClick={() => setF(k)} className={clsx('mono rounded-md px-1.5 py-0.5 text-[11px]', f === k ? 'bg-ink text-white' : 'text-ink-2 hover:bg-white/70')}>{k}</button>
        ))}
      </div>
      <div ref={ref} tabIndex={0} role="log" aria-label="Event console" onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }} className="scroll-panel mono min-h-0 flex-1 space-y-0.5 rounded-chip bg-white/80 p-2 text-[11px] leading-snug">
        {shown.length < total && <div className="text-ink-3">… {total - shown.length} earlier events (filter to narrow)</div>}
        {shown.map((e) => <ConsoleRow key={e.seq} e={e} />)}
      </div>
    </Glass>
  );
}

function useElapsed(start: string | null, end: string | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!start || end) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [start, end]);
  return start ? ((end ? Date.parse(end) : now) - Date.parse(start)) / 1000 : 0;
}

// ------------------------------------------------------------------ scene

export default function LivePipeline() {
  const { id = '' } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const run = useRun(id, true);
  const live = useRunEvents(id);
  const cancel = useCancel(id);
  const s = live.state;
  const metrics = useMetrics(id, true);
  const space = useSpace();
  const { set: setSpace } = space;
  const elapsed = useElapsed(s.phase.startedAt ?? run.data?.started_at ?? null, s.phase.endedAt ?? run.data?.finished_at ?? null);
  const wasRunning = useRef<boolean | null>(null);
  const [pulse, setPulse] = useState(0);
  if (wasRunning.current === null && run.data) wasRunning.current = !['succeeded', 'failed', 'cancelled'].includes(run.data.status);

  // Back layer: real page thumbnails, lit by real page events.
  useEffect(() => {
    let alive = true;
    renderThumbs(`run:${id}`, `/api/runs/${encodeURIComponent(id)}/document`)
      .then((pages) => alive && setSpace({ pages, mode: 'carousel' }))
      .catch(() => undefined);
    return () => {
      alive = false;
      setSpace({ mode: 'none', pages: [], energy: 0, lit: {} });
    };
  }, [id, setSpace]);
  const litKey = s.pages.map((p) => `${p.kind}${p.ocr}${p.read ? 1 : 0}`).join('');
  useEffect(() => {
    const lit: Record<number, 'native' | 'ocr' | 'reading'> = {};
    s.pages.forEach((p, i) => {
      if (p.ocr === 'running') lit[i] = 'reading';
      else if (p.read) lit[i] = p.kind === 'scanned' || p.kind === 'mixed' ? 'ocr' : 'native';
    });
    setSpace({ lit, energy: ['running', 'starting'].includes(s.phase.status) ? 0.85 : 0.2 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [litKey, s.phase.status, setSpace]);

  // Completion: one gradient pulse, then surface into the Run scene (only when witnessed live).
  useEffect(() => {
    if (s.phase.status !== 'done') return;
    void qc.invalidateQueries({ queryKey: keys.run(id) });
    void qc.invalidateQueries({ queryKey: ['metrics', id] });
    if (!wasRunning.current) return;
    setPulse((p) => p + 1);
    setSpace({ pulse: Date.now() });
    const t = window.setTimeout(() => nav(`/runs/${id}`), 2200);
    return () => window.clearTimeout(t);
  }, [s.phase.status, id, nav, qc, setSpace]);

  if (run.isError) return <Scene><Failure message={run.error.message} onRetry={() => void run.refetch()} /></Scene>;
  const r = run.data;
  const running = ['queued', 'starting', 'running'].includes(s.phase.status);

  return (
    <Scene>
      <div className="flex h-full min-h-0 flex-col gap-3">
        {/* HUD top */}
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Chip s={s.phase.status === 'done' ? 'ok' : s.phase.status === 'failed' ? 'bad' : s.phase.status === 'cancelled' ? 'idle' : 'live'} mono>{s.phase.status}</Chip>
              <Mono className="truncate text-xs text-ink-2">trace_id={r?.check_id ?? '—'}</Mono>
              {r && !r.reference.policy_included && <Chip s="idle" dashed mono tip={r.reference.policy_reason ?? undefined}>policy excluded</Chip>}
            </div>
            <h1 className="mt-1 truncate text-xl" title={r?.display_name}>{r?.display_name ?? 'Live pipeline'}</h1>
          </div>
          <div className="flex gap-2">
            {([['VERIFIED', s.agreed, 'text-ok-ink'], ['DISPUTED', s.needsReview.length, 'text-warn-ink'], ['QUARANTINED', s.setAside, 'text-bad-ink'], ['GAPS', s.coverage.done ? s.coverage.flagged : null, 'text-g2']] as const).map(([k, v, c]) => (
              <Glass key={k} className="min-w-[104px] px-4 py-2">
                <div className="label !text-[10px]">{k}</div>
                <div className={clsx('mono text-xl font-light', c)}><Roll value={v} /></div>
              </Glass>
            ))}
          </div>
        </div>
        <Ribbon s={s} />
        {!space.enabled && s.pages.length > 0 && (
          <div className="flex flex-wrap gap-1" aria-label="Pages">
            {s.pages.map((p) => (
              <span key={p.page} title={`p${p.page} ${p.kind}`} className={clsx('relative h-5 w-4 overflow-hidden rounded-[3px] border', !p.read ? 'border-hair bg-white' : p.kind === 'scanned' || p.kind === 'mixed' ? 'border-dashed border-bad bg-[#FEF2F2]' : 'border-ok bg-[#ECFDF5]')}>
                {p.ocr === 'running' && <span className="sweep absolute inset-x-0 top-0 h-full bg-gradient-to-b from-transparent via-bad/40 to-transparent" />}
              </span>
            ))}
          </div>
        )}

        {/* middle + right */}
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_360px] gap-3">
          {/* scrim: text never sits directly over the moving 3D carousel */}
          <Glass className="relative min-h-0 p-4 !bg-white/[.86] ![backdrop-filter:none]">
            <Graph state={s} events={live.events} slots={metrics.data?.slots ?? []} pulse={pulse} />
            <AnimatePresence>
              {s.phase.status === 'done' && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="absolute bottom-4 right-4">
                  <Btn kind="grad" icon={ArrowUpRight} onClick={() => nav(`/runs/${id}`)}>Surface to run</Btn>
                </motion.div>
              )}
            </AnimatePresence>
            {(s.phase.status === 'failed' || s.phase.status === 'cancelled') && (
              <div className="absolute inset-x-4 bottom-4"><Failure message={r?.error?.message ?? s.phase.message} detail={r?.error?.technical ?? null} /></div>
            )}
            {s.stages.find.status === 'active' && s.firstCount == null && (
              <div className="mono absolute left-4 top-4 rounded-chip bg-white/80 px-2 py-1 text-[11px] text-ink-2">a1 per-clause progress: {NOT_REPORTED} (batches report once)</div>
            )}
          </Glass>
          <Console events={live.events} />
        </div>

        {/* dock */}
        <Glass className="flex items-center gap-6 px-5 py-2.5">
          <span className="mono flex items-center gap-2 text-sm"><Clock className="h-4 w-4 text-ink-2" strokeWidth={1.5} aria-hidden />{fmtClock(elapsed)}</span>
          {s.phase.status === 'queued' && <span className="mono text-sm text-ink-2">queue_position={r?.queue_position ?? '—'}</span>}
          <span className="truncate text-sm text-ink-2" aria-live="polite">{s.preparingPolicy ? 'loading bank policy (no events emitted)' : s.phase.message}</span>
          {!live.connected && running && <span className="text-sm text-warn-ink">reconnecting…</span>}
          <div className="ml-auto flex items-center gap-2">
            {running && <Btn kind="danger" size="sm" busy={cancel.isPending} onClick={() => window.confirm('Cancel this run?') && cancel.mutate()}>Cancel</Btn>}
          </div>
        </Glass>
      </div>
    </Scene>
  );
}
