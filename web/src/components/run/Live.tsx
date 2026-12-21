import * as Collapsible from '@radix-ui/react-collapsible';
import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  Check,
  ChevronUp,
  Clock,
  Code2,
  Cpu,
  FileText,
  Gavel,
  Loader2,
  Scale,
  ScrollText,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from 'lucide-react';
import { memo, useEffect, useRef, useState } from 'react';
import type { UiEvent } from '@/api/types';
import { Button, Pill, Tip } from '@/components/ui';
import { fmtClock, fmtTime, plural } from '@/lib/format';
import { STAGES, type LiveState, type PageTile, type PairKey, type StageKey } from '@/lib/runState';
import { ROLES, STAGE_HINT, STAGE_LABEL } from '@/lib/vocab';

const ease = [0.22, 1, 0.36, 1] as const;

// ===================================================================== Pipeline ribbon

function DrawCheck() {
  const reduce = useReducedMotion();
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden>
      <motion.path
        d="M5 12.5l4.5 4.5L19 7.5"
        fill="none"
        stroke="currentColor"
        strokeWidth={3}
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray={24}
        initial={{ strokeDashoffset: reduce ? 0 : 24 }}
        animate={{ strokeDashoffset: 0 }}
        transition={{ duration: 0.35, ease: 'easeOut' }}
      />
    </svg>
  );
}

const StageNode = memo(function StageNode({ k, index, status, reason }: { k: StageKey; index: number; status: string; reason: string | null }) {
  const reduce = useReducedMotion();
  const tip = status === 'failed' && reason ? reason : status === 'skipped' && reason ? `Skipped — ${reason}` : STAGE_HINT[k];
  return (
    <Tip content={tip}>
      <li tabIndex={0} className="flex min-w-0 flex-1 flex-col items-center gap-2 text-center outline-none" aria-label={`${STAGE_LABEL[k]}: ${status}`}>
        <motion.span
          className={clsx(
            'relative z-10 flex h-9 w-9 items-center justify-center rounded-full border-2 text-sm font-semibold transition-colors duration-300',
            status === 'waiting' && 'border-line bg-white text-ink-500',
            status === 'active' && 'animate-glow border-accent bg-white text-accent',
            status === 'done' && 'border-accent bg-accent text-white',
            status === 'failed' && 'border-danger bg-danger text-white',
            status === 'skipped' && 'border-dashed border-neutral/50 bg-white text-ink-500',
          )}
          animate={status === 'failed' && !reduce ? { x: [0, -5, 5, -3, 3, 0] } : { x: 0 }}
          transition={{ duration: 0.45 }}
        >
          {status === 'done' ? <DrawCheck /> : status === 'failed' ? <X className="h-4 w-4" aria-hidden /> : status === 'active' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : index + 1}
        </motion.span>
        <span className={clsx('px-1 text-sm leading-tight', status === 'active' ? 'font-medium text-accent' : status === 'failed' ? 'font-medium text-danger' : status === 'waiting' ? 'text-ink-500' : 'text-ink-700')}>
          {STAGE_LABEL[k]}
        </span>
      </li>
    </Tip>
  );
});

export function PipelineRibbon({ state }: { state: LiveState }) {
  const done = STAGES.filter((k) => ['done', 'skipped'].includes(state.stages[k].status)).length;
  const lastTouched = Math.max(
    0,
    ...STAGES.map((k, i) => (state.stages[k].status !== 'waiting' ? i : 0)),
  );
  const fill = Math.min(1, (state.analysisDone || state.phase.status === 'done' ? STAGES.length - 1 : Math.max(done, lastTouched)) / (STAGES.length - 1));
  return (
    <div className="card px-4 py-5 sm:px-6">
      <ol className="relative flex items-start" aria-label="Check progress">
        <div className="absolute left-[7%] right-[7%] top-[17px] h-0.5 bg-line" aria-hidden>
          <motion.div className="h-full origin-left bg-accent" initial={false} animate={{ scaleX: fill }} transition={{ duration: 0.5, ease }} />
        </div>
        {STAGES.map((k, i) => (
          <StageNode key={k} k={k} index={i} status={state.stages[k].status} reason={state.stages[k].reason} />
        ))}
      </ol>
    </div>
  );
}

// ===================================================================== Page grid (Read)

const Tile = memo(function Tile({ t }: { t: PageTile }) {
  const scanned = t.kind === 'scanned' || t.kind === 'mixed';
  const label = `Page ${t.page}: ${!t.read ? 'not read yet' : scanned ? (t.ocr === 'running' ? 'scanned, being read with OCR' : t.ocr === 'done' ? 'scanned, read' : 'scanned') : t.kind === 'digital' ? 'digital text' : t.kind === 'empty' ? 'blank' : 'read'}${t.warn ? ', please double-check' : ''}`;
  return (
    <Tip content={label}>
      <li
        tabIndex={0}
        aria-label={label}
        className={clsx(
          'relative h-12 w-9 overflow-hidden rounded-md border transition-colors duration-300',
          !t.read && 'border-line bg-white',
          t.read && t.kind === 'digital' && 'border-[#CBD5E1] bg-[#E2E8F0]',
          t.read && t.kind === 'unknown' && 'border-line bg-neutral-bg',
          t.read && t.kind === 'empty' && 'border-dashed border-line bg-white',
          t.read && scanned && 'border-accent/30 bg-accent-soft',
          t.ocr === 'failed' && 'border-danger/40 bg-danger-bg',
        )}
      >
        {t.read && t.kind === 'digital' && (
          <span aria-hidden className="absolute inset-x-1.5 top-2 space-y-1">
            <span className="block h-0.5 rounded bg-[#94A3B8]" />
            <span className="block h-0.5 w-3/4 rounded bg-[#94A3B8]" />
            <span className="block h-0.5 rounded bg-[#94A3B8]" />
          </span>
        )}
        {t.ocr === 'running' && <span aria-hidden className="absolute inset-x-0 top-0 h-full animate-scan bg-gradient-to-b from-transparent via-accent/40 to-transparent" />}
        {scanned && t.ocr === 'done' && <span aria-hidden className="absolute inset-x-0 bottom-0 bg-accent py-px text-center text-[9px] font-semibold uppercase tracking-wide text-white">Scan</span>}
        {t.warn && <span aria-hidden className="absolute right-0 top-0 h-0 w-0 border-l-[10px] border-t-[10px] border-l-transparent border-t-review" />}
      </li>
    </Tip>
  );
});

export function PageGrid({ state }: { state: LiveState }) {
  const total = state.totalPages ?? state.pages.length;
  const tiles: PageTile[] = Array.from({ length: total }, (_, i) => state.pages[i] ?? { page: i + 1, read: false, kind: 'unknown', ocr: 'none', warn: false, confidence: null });
  const warn = tiles.filter((t) => t.warn).length;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <p className="num text-lg font-semibold text-ink-900" aria-live="polite">
          {total ? `Page ${Math.min(state.pagesRead, total)} of ${total}` : 'Opening the circular…'}
        </p>
        <div className="flex flex-wrap gap-3 text-sm text-ink-500">
          <Legend className="border-[#CBD5E1] bg-[#E2E8F0]" label="Digital" />
          <Legend className="border-accent/30 bg-accent-soft" label="Scanned" />
          {warn > 0 && <span className="text-review">{plural(warn, 'page')} to double-check</span>}
        </div>
      </div>
      {state.scannedTotal > 0 && (
        <p className="mb-3 text-sm text-ink-700">
          Scanned pages read with OCR: <span className="num font-medium">{state.scannedDone} of {state.scannedTotal}</span>
        </p>
      )}
      <ul className="flex flex-wrap gap-1.5" aria-label="Pages">
        {tiles.map((t) => (
          <Tile key={t.page} t={t} />
        ))}
      </ul>
    </div>
  );
}

function Legend({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={clsx('h-3 w-2.5 rounded-sm border', className)} aria-hidden /> {label}
    </span>
  );
}

// ===================================================================== Live requirement list

type RowPhase = 'missing' | 'both' | 'one' | 'waiting';
const ROW_PILL: Record<RowPhase, { tone: 'danger' | 'accent' | 'review' | 'neutral'; text: string; tip: string }> = {
  missing: { tone: 'danger', text: 'Wording not found — set aside', tip: 'This quote could not be found word for word in the circular.' },
  both: { tone: 'accent', text: 'Both readers quoted this', tip: 'Both readers quoted the same wording. Whether they agree on what it requires is decided when the readers are compared.' },
  one: { tone: 'review', text: 'Only one reader quoted this', tip: 'Only one of the two readers quoted this wording.' },
  waiting: { tone: 'neutral', text: 'Waiting for second reader', tip: 'The second reader has not finished yet.' },
};

// Memoised by value: the reducer returns new objects per batch, but a row only re-renders when
// its own wording or reader status changes. No layout animation: rows are only ever appended.
const LiveRow = memo(function LiveRow({ clause, quote, phase, reduce }: { clause: string | null; quote: string; phase: RowPhase; reduce: boolean }) {
  const pill = ROW_PILL[phase];
  return (
    <motion.li
      initial={reduce ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease }}
      className="flex items-start gap-3 rounded-lg border border-line bg-white p-3"
    >
      <div className="min-w-0 flex-1">
        <div className="mb-0.5 text-sm text-ink-500">{clause ?? 'Clause'}</div>
        <p className="line-clamp-2 text-ink-900">“{quote}”</p>
      </div>
      <motion.div key={pill.text} initial={reduce ? false : { opacity: 0, scale: 0.92 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.2 }}>
        <Pill tone={pill.tone} tip={pill.tip} icon={pill.tone === 'accent' ? Check : undefined}>
          {pill.text}
        </Pill>
      </motion.div>
    </motion.li>
  );
});

export function LiveRequirements({ state }: { state: LiveState }) {
  const reduce = useReducedMotion();
  const rows = state.requirements;
  const compared = state.stages.readers.status === 'done';
  if (!rows.length) {
    return (
      <p className="text-ink-500">
        {state.stages.find.status === 'active'
          ? 'The first reader is working through all clauses. The backend reports its list when it finishes reading, so requirements appear together at that moment.'
          : 'Requirements will appear here as they are found.'}
      </p>
    );
  }
  return (
    <div>
      <p className="mb-3 text-sm text-ink-500">
        {plural(rows.length, 'quote')} found so far. The final status of each requirement is decided when the readers are compared.
      </p>
      <ul className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
        {rows.map((r) => (
          <LiveRow
            key={r.key}
            clause={r.clause}
            quote={r.quote}
            phase={!r.found ? 'missing' : r.first && r.second ? 'both' : state.stages.check.status === 'done' || compared ? 'one' : 'waiting'}
            reduce={!!reduce}
          />
        ))}
      </ul>
    </div>
  );
}

// ===================================================================== Reader counters

function Counter({ label, value, tone, tip }: { label: string; value: number | null; tone: 'success' | 'review' | 'danger'; tip: string }) {
  const color = { success: 'text-success', review: 'text-review', danger: 'text-danger' }[tone];
  return (
    <Tip content={tip}>
      <div tabIndex={0} className="card flex-1 p-4">
        <div className="text-sm text-ink-500">{label}</div>
        <motion.div key={value ?? -1} initial={{ opacity: 0.4, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }} className={clsx('num text-2xl font-semibold', value === null ? 'text-ink-500' : color)}>
          {value ?? '—'}
        </motion.div>
      </div>
    </Tip>
  );
}

export function ReaderCounters({ state }: { state: LiveState }) {
  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row">
        <Counter label="Confirmed" value={state.agreed} tone="success" tip="Both readers listed the requirement the same way." />
        <Counter label="Needs review" value={state.stages.readers.status === 'done' ? state.needsReview.length : null} tone="review" tip="Disputed items reported so far as they go to a second opinion." />
        <Counter label="Set aside" value={state.stages.find.status !== 'waiting' ? state.setAside : null} tone="danger" tip="Quotes whose wording could not be found in the circular." />
      </div>
      {state.firstCount !== null && (
        <p className="mt-3 text-sm text-ink-500">
          First reader listed {state.firstCount}; second reader listed {state.secondCount ?? '…'}.
          {state.readersAgree === false && ' Where they differ, a person decides — nothing is dropped.'}
        </p>
      )}
      {state.coverage.done && (
        <p className={clsx('mt-2 text-sm', state.coverage.flagged ? 'text-review' : 'text-success')}>
          {state.coverage.flagged
            ? `Gap finder: ${plural(state.coverage.flagged, 'clause')} may contain a requirement nobody listed — flagged for review.`
            : 'Gap finder: every clause with requirement language was covered.'}
        </p>
      )}
    </div>
  );
}

// ===================================================================== Second opinion

function RoleCard({ icon: Icon, name, state, last }: { icon: typeof Gavel; name: string; state: 'waiting' | 'working' | 'done'; last?: string | null }) {
  return (
    <div
      className={clsx(
        'flex flex-1 items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors duration-300',
        state === 'waiting' && 'border-line text-ink-500',
        state === 'working' && 'shimmer-border text-accent',
        state === 'done' && 'border-accent/20 bg-accent-soft text-ink-900',
      )}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden />
      <span className="truncate">{last ?? name}</span>
      {state === 'done' && <Check className="ml-auto h-4 w-4 shrink-0 text-accent" aria-hidden />}
    </div>
  );
}

export function DebateRows({ state }: { state: LiveState }) {
  const reduce = useReducedMotion();
  if (!state.debates.length) {
    return <p className="text-ink-500">{state.analysisDone ? 'No disputed items needed a second opinion.' : 'Disputed items will appear here one at a time.'}</p>;
  }
  return (
    <ul className="max-h-[440px] space-y-3 overflow-y-auto pr-1">
      <AnimatePresence initial={false}>
        {state.debates.map((d) => (
          <motion.li key={d.ref} initial={reduce ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease }} className="rounded-lg border border-line p-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-ink-900">
                {d.label}
                {d.clause && <span className="font-normal text-ink-500"> · {d.clause}</span>}
              </span>
              {d.rulingLabel && (
                <Pill tone={d.ruling === 'applies' ? 'accent' : 'review'} tip="The Judge’s ruling is a recommendation; a person still reviews disputed items.">
                  {d.rulingLabel.replace("Judge's ruling: ", 'Ruling: ')}
                  {d.confidence !== null ? ` · ${Math.round(d.confidence * 100)}% sure` : ''}
                </Pill>
              )}
            </div>
            <div className="flex flex-col gap-2 sm:flex-row">
              <RoleCard icon={ThumbsUp} name="Advocate" state={d.advocate} last={d.advocate === 'done' ? 'Advocate argued' : null} />
              <RoleCard icon={ThumbsDown} name="Challenger" state={d.challenger} last={d.challenger === 'done' ? 'Challenger argued' : null} />
              <RoleCard icon={Gavel} name="Judge" state={d.judge} last={d.judge === 'done' ? 'Judge decided' : null} />
            </div>
          </motion.li>
        ))}
      </AnimatePresence>
    </ul>
  );
}

// ===================================================================== Compare diagram

type EdgeState = 'idle' | 'working' | 'diff' | 'clean' | 'not_checked' | 'partial';

function edgeOf(state: LiveState, k: PairKey): { s: EdgeState; label: string; tip: string } {
  const p = state.pairs[k];
  const running = state.stages.compare.status === 'active';
  if (p.compared === 0 && p.notCompared === 0) return { s: running ? 'working' : 'idle', label: running ? 'Comparing…' : 'Waiting', tip: 'Not compared yet.' };
  if (p.compared === 0) {
    return { s: running ? 'working' : 'not_checked', label: 'Not checked', tip: `Not checked — ${p.reasons.join('; ')}` };
  }
  if (p.differences > 0) return { s: running ? 'working' : 'diff', label: `${plural(p.differences, 'difference')}`, tip: `${p.differences} difference(s) in ${p.compared} compared requirement(s).` };
  if (p.notCompared > 0) return { s: running ? 'working' : 'partial', label: `No differences in ${p.compared}; ${p.notCompared} not checked`, tip: `Not checked for ${p.notCompared}: ${p.reasons.join('; ')}` };
  return { s: running ? 'working' : 'clean', label: 'No differences', tip: `All ${p.compared} compared requirement(s) match.` };
}

const EDGE_STYLE: Record<EdgeState, { stroke: string; dash?: string; text: string }> = {
  idle: { stroke: '#E5E7EB', text: 'text-ink-500' },
  working: { stroke: '#1E40AF', dash: '6 6', text: 'text-accent' },
  diff: { stroke: '#B91C1C', text: 'text-danger' },
  clean: { stroke: '#15803D', text: 'text-success' },
  partial: { stroke: '#15803D', dash: '2 0', text: 'text-success' },
  not_checked: { stroke: '#94A3B8', dash: '5 5', text: 'text-ink-500' },
};

export function CompareDiagram({ state }: { state: LiveState }) {
  const reduce = useReducedMotion();
  const edges: { k: PairKey; x1: number; y1: number; x2: number; y2: number; lx: number; ly: number; title: string }[] = [
    { k: 'circular_policy', x1: 150, y1: 70, x2: 70, y2: 215, lx: 40, ly: 140, title: 'Circular ↔ Policy' },
    { k: 'circular_rule', x1: 210, y1: 70, x2: 290, y2: 215, lx: 320, ly: 140, title: 'Circular ↔ System rule' },
    { k: 'policy_rule', x1: 105, y1: 240, x2: 255, y2: 240, lx: 180, ly: 275, title: 'Mismatch check' },
  ];
  const nodes = [
    { x: 180, y: 45, label: 'Circular', icon: ScrollText },
    { x: 60, y: 240, label: 'Bank policy', icon: FileText },
    { x: 300, y: 240, label: 'System rule', icon: Code2 },
  ];
  return (
    <div className="flex flex-col items-center gap-4 lg:flex-row lg:items-start">
      <svg viewBox="0 0 360 300" className="w-full max-w-[420px]" role="img" aria-label="Comparison between circular, bank policy and system rule">
        {edges.map((e) => {
          const st = edgeOf(state, e.k);
          const sty = EDGE_STYLE[st.s];
          return (
            <g key={e.k}>
              <motion.line
                x1={e.x1}
                y1={e.y1}
                x2={e.x2}
                y2={e.y2}
                stroke={sty.stroke}
                strokeWidth={3}
                strokeLinecap="round"
                strokeDasharray={sty.dash}
                initial={false}
                animate={st.s === 'working' && !reduce ? { strokeDashoffset: [0, -24] } : { strokeDashoffset: 0 }}
                transition={st.s === 'working' ? { duration: 1, repeat: Infinity, ease: 'linear' } : { duration: 0.2 }}
              />
            </g>
          );
        })}
        {nodes.map((n) => (
          <g key={n.label}>
            <circle cx={n.x} cy={n.y} r={32} fill="#fff" stroke="#E5E7EB" strokeWidth={1.5} />
            <foreignObject x={n.x - 12} y={n.y - 14} width={24} height={24}>
              <n.icon className="h-6 w-6 text-accent" aria-hidden />
            </foreignObject>
            <text x={n.x} y={n.y + 50} textAnchor="middle" className="fill-ink-900 text-[13px] font-medium">
              {n.label}
            </text>
          </g>
        ))}
      </svg>
      <ul className="w-full space-y-2 lg:max-w-[320px]">
        {edges.map((e) => {
          const st = edgeOf(state, e.k);
          const tone = st.s === 'diff' ? 'danger' : st.s === 'clean' || st.s === 'partial' ? 'success' : st.s === 'working' ? 'accent' : 'neutral';
          return (
            <li key={e.k} className="flex items-center justify-between gap-3 rounded-lg border border-line p-3">
              <span className="text-sm font-medium text-ink-900">{e.title}</span>
              <Pill tone={tone} dashed={st.s === 'not_checked'} tip={st.tip} icon={st.s === 'working' ? Loader2 : undefined}>
                {st.label}
              </Pill>
            </li>
          );
        })}
        <li className="px-1 text-sm text-ink-500">
          {state.rulesMatched > 0 ? `System rule found for ${plural(state.rulesMatched, 'requirement')}.` : null}
        </li>
      </ul>
    </div>
  );
}

// ===================================================================== Suggested changes (live)

const CHANGE_TYPE: Record<string, string> = {
  policy_redraft: 'Update bank policy',
  rule_change: 'Update system rule',
  policy_vs_rule_drift: 'Fix mismatch between policy and rule',
  conflict: 'Resolve conflict',
};

export function LiveChanges({ state }: { state: LiveState }) {
  const reduce = useReducedMotion();
  if (!state.changes.length) {
    return <p className="text-ink-500">{state.analysisDone ? 'No changes were suggested.' : 'Suggested changes appear here one by one.'}</p>;
  }
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      <AnimatePresence initial={false}>
        {state.changes.map((c) => (
          <motion.li key={`${c.ref}-${c.seq}`} initial={reduce ? false : { opacity: 0, y: 12, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.3, ease }} className="card p-4">
            <div className="flex items-center gap-2 text-sm text-ink-500">
              <Sparkles className="h-4 w-4 text-accent" aria-hidden /> {c.ref.startsWith('D') ? `Disputed item ${c.ref.slice(1)}` : c.ref}
            </div>
            <div className="mt-1 font-medium text-ink-900">{c.types.map((t) => CHANGE_TYPE[t] ?? 'Suggested change').join(' · ')}</div>
            <div className="mt-2">
              <Pill tone="review">Needs your approval before anything changes</Pill>
            </div>
          </motion.li>
        ))}
      </AnimatePresence>
    </ul>
  );
}

// ===================================================================== Who's working now

export function RolesPanel({ state }: { state: LiveState }) {
  return (
    <aside className="card p-4" aria-label="Who’s working now">
      <h2 className="mb-3 text-lg font-semibold">Who’s working now</h2>
      <ul className="space-y-2">
        {ROLES.map((r) => {
          const st = state.roles[r.key];
          return (
            <li
              key={r.key}
              className={clsx(
                'rounded-lg border p-3 transition-colors duration-300',
                st.state === 'working' && 'shimmer-border',
                st.state === 'idle' && 'border-line opacity-70',
                st.state === 'done' && 'border-line',
                st.state === 'failed' && 'border-danger/30 bg-danger-bg',
              )}
            >
              <div className="flex items-center gap-2">
                <span className={clsx('flex h-6 w-6 shrink-0 items-center justify-center rounded-md', st.state === 'working' ? 'bg-accent text-white' : st.state === 'done' ? 'bg-accent-soft text-accent' : 'bg-neutral-bg text-ink-500')}>
                  {st.state === 'done' ? <Check className="h-3.5 w-3.5" aria-hidden /> : st.state === 'working' ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : r.code ? <Cpu className="h-3.5 w-3.5" aria-hidden /> : <Scale className="h-3.5 w-3.5" aria-hidden />}
                </span>
                <span className="font-medium text-ink-900">{r.name}</span>
                <span className="ml-auto text-xs text-ink-500">{r.code ? 'code' : 'AI'}</span>
              </div>
              <p className="mt-1 text-sm text-ink-500">{r.description}</p>
              {st.text && (
                <p className={clsx('mt-1 truncate text-sm', st.state === 'working' ? 'text-accent' : 'text-ink-700')} title={st.text} aria-live={st.state === 'working' ? 'polite' : undefined}>
                  {st.text}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}

// ===================================================================== Status dock + technical log

function useElapsed(start: string | null, end: string | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!start || end) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [start, end]);
  if (!start) return 0;
  return ((end ? new Date(end).getTime() : now) - new Date(start).getTime()) / 1000;
}

export function StatusDock({
  state,
  events,
  queuePosition,
  onCancel,
  cancelling,
  connected,
}: {
  state: LiveState;
  events: UiEvent[];
  queuePosition: number | null | undefined;
  onCancel: () => void;
  cancelling: boolean;
  connected: boolean;
}) {
  const elapsed = useElapsed(state.phase.startedAt, state.phase.endedAt);
  const [open, setOpen] = useState(false);
  const idx = STAGES.reduce((acc, k, i) => (state.stages[k].status !== 'waiting' ? i : acc), -1);
  const running = ['queued', 'starting', 'running'].includes(state.phase.status);
  return (
    <div className="glass sticky bottom-0 z-20 -mx-4 mt-8 border-t border-line sm:-mx-8">
      <Collapsible.Root open={open} onOpenChange={setOpen}>
        <Collapsible.Content>
          <TechLog events={events} />
        </Collapsible.Content>
        <div className="mx-auto flex max-w-content flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-8">
          <span className="flex items-center gap-2 text-sm text-ink-700">
            <Clock className="h-4 w-4 text-ink-500" aria-hidden />
            <span className="num font-medium">{fmtClock(elapsed)}</span> elapsed
          </span>
          <span className="text-sm text-ink-700">
            {state.phase.status === 'queued' ? (
              <>Waiting to start{queuePosition ? <> · <span className="num font-medium">position {queuePosition}</span> in line</> : null}</>
            ) : (
              <>Stage <span className="num font-medium">{Math.max(1, idx + 1)}</span> of 7</>
            )}
          </span>
          <span className="hidden text-sm text-ink-500 sm:inline" aria-live="polite">{state.preparingPolicy ? 'Preparing your bank policy for comparison' : state.phase.message}</span>
          {!connected && running && <span className="text-sm text-review">Reconnecting…</span>}
          <div className="ml-auto flex items-center gap-2">
            <Collapsible.Trigger asChild>
              <Button variant="ghost" size="sm" icon={ChevronUp} aria-label={open ? 'Hide technical log' : 'Show technical log'}>
                Technical log
              </Button>
            </Collapsible.Trigger>
            {running && (
              <Button variant="danger" size="sm" loading={cancelling} onClick={onCancel}>
                Cancel
              </Button>
            )}
          </div>
        </div>
      </Collapsible.Root>
    </div>
  );
}

function TechLog({ events }: { events: UiEvent[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [events.length]);
  const shown = events.slice(-400);
  return (
    <div
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }}
      className="max-h-64 overflow-y-auto border-b border-line bg-white/90 px-4 py-2 font-mono text-xs text-ink-700 sm:px-8"
      role="log"
      aria-label="Technical log"
    >
      {events.length > shown.length && <div className="text-ink-500">… {events.length - shown.length} earlier events</div>}
      {shown.map((e) => (
        <div key={e.seq} className="flex gap-3 whitespace-nowrap">
          <span className="text-ink-500">{String(e.seq).padStart(4, ' ')}</span>
          <span className="text-ink-500">{fmtTime(e.ts)}</span>
          <span className={clsx(e.status === 'failed' ? 'text-danger' : e.status === 'warning' ? 'text-review' : 'text-ink-700')}>{e.message}</span>
          <span className="text-ink-500">{String((e.detail as Record<string, unknown>)?.raw ?? e.kind)}</span>
        </div>
      ))}
    </div>
  );
}
