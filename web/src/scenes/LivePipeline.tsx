import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowUpRight, Clock, Play, ScrollText, ShieldCheck } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { keys, useCancel, useRun } from '@/api/queries';
import { useMetrics } from '@/api/studio';
import type { UiEvent } from '@/api/types';
import { useRunEvents } from '@/api/useRunEvents';
import { buildAgentRecords } from '@/lib/agentRegistry';
import { fmtClock } from '@/lib/format';
import { commandCenterUrl, reviewUrl } from '@/lib/routes';
import { initialState, reduce, type LiveState, type RoleKey, type StageKey } from '@/lib/runState';
import { Scene } from '@/shell/Shell';
import { useSpace } from '@/three/SpaceContext';
import { Btn, Chip, Empty, Failure, Glass, Mono, Roll } from '@/ui/kit';
import { LiveExecutionTree } from './LiveExecutionTree';
import { LiveLogsDrawer } from './LiveLogsDrawer';
import { LiveMap } from './LiveMap';
import { LiveWorkbench } from './LiveWorkbench';

export default function LivePipeline() {
  const { id = '' } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const reducedMotion = useReducedMotion();
  const space = useSpace();
  const run = useRun(id, true);
  const cancel = useCancel(id);
  const finished = Boolean(run.data && ['succeeded', 'failed', 'cancelled'].includes(run.data.status));
  // History loads at once; the live stream is opened only once the run is known to be running
  // (opening it first and then re-fetching history for a finished run downloaded every event twice).
  const live = useRunEvents(id, run.data ? finished : undefined);
  // Whether this page ever saw the run unfinished. Only then can run/metrics/list change when the
  // stream ends; for a run that was already finished, refetching them returned identical data.
  const sawLive = useRef(false);
  if (run.data && !finished) sawLive.current = true;
  const metrics = useMetrics(id, false);

  const [replaying, setReplaying] = useState(false);
  const [replayIndex, setReplayIndex] = useState(0);

  const { set: setSpace } = space;
  useEffect(() => {
    setSpace({ mode: 'none', energy: 0, pages: [] });
  }, [setSpace]);

  useEffect(() => {
    if (!replaying) return;
    if (replayIndex >= live.events.length) {
      const doneT = window.setTimeout(() => setReplaying(false), 700);
      return () => window.clearTimeout(doneT);
    }
    const t = window.setTimeout(() => setReplayIndex((i) => Math.min(live.events.length, i + 2)), 140);
    return () => window.clearTimeout(t);
  }, [replaying, replayIndex, live.events.length]);

  const activeEvents = useMemo(
    () => (replaying ? live.events.slice(0, replayIndex) : live.events),
    [replaying, replayIndex, live.events],
  );

  const s = useMemo(() => {
    if (!replaying) return live.state;
    return reduce(initialState(), activeEvents);
  }, [replaying, live.state, activeEvents]);

  const agents = useMemo(() => buildAgentRecords(s, activeEvents), [s, activeEvents]);

  // 700ms completion hold before spotlight hands over
  const [holdingSlot, setHoldingSlot] = useState<string | null>(null);
  const prevRunningRef = useRef<string[]>([]);
  useEffect(() => {
    const curRunning = agents.filter((a) => a.status === 'running').map((a) => a.slot);
    const finished = prevRunningRef.current.find((slot) => {
      const rec = agents.find((a) => a.slot === slot);
      return rec && rec.status === 'completed';
    });
    prevRunningRef.current = curRunning;
    if (finished && !reducedMotion) {
      setHoldingSlot(finished);
      const t = window.setTimeout(() => setHoldingSlot(null), 700);
      return () => window.clearTimeout(t);
    }
  }, [agents, reducedMotion]);

  const spotlightAgents = useMemo(() => {
    const failed = agents.filter((a) => a.status === 'failed');
    if (failed.length) return failed.slice(0, 2);
    if (holdingSlot) {
      const held = agents.find((a) => a.slot === holdingSlot);
      if (held) return [held];
    }
    const active = agents.filter((a) => a.status === 'running');
    if (active.length) return active.slice(0, 2);
    return [];
  }, [agents, holdingSlot]);

  useEffect(() => {
    if ((s.phase.status === 'done' || s.phase.status === 'failed' || s.phase.status === 'cancelled') && sawLive.current) {
      void qc.invalidateQueries({ queryKey: keys.run(id) });
      void qc.invalidateQueries({ queryKey: ['metrics', id] });
      void qc.invalidateQueries({ queryKey: ['runs'] });
    }
  }, [s.phase.status, id, qc]);

  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!['queued', 'starting', 'running'].includes(s.phase.status) && !replaying) return;
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, [s.phase.status, replaying]);

  const [logsOpen, setLogsOpen] = useState(false);
  const [logsSlot, setLogsSlot] = useState<string | null>(null);
  const openLogs = (slot: string | null) => {
    setLogsSlot(slot);
    setLogsOpen(true);
  };

  const r = run.data;
  const elapsed = s.phase.startedAt
    ? ((s.phase.endedAt ? Date.parse(s.phase.endedAt) : now) - Date.parse(s.phase.startedAt)) / 1000
    : 0;
  const running = ['queued', 'starting', 'running'].includes(s.phase.status) || replaying;
  const showTree = s.phase.status === 'done' && !replaying && !holdingSlot;

  if (run.isError) {
    return (
      <Scene>
        <div className="mx-auto max-w-lg py-16">
          <Empty
            title="Run not found"
            action={<Btn kind="primary" onClick={() => nav(commandCenterUrl())}>Back to Command Center</Btn>}
          />
        </div>
      </Scene>
    );
  }

  return (
    <Scene fixed>
      <div className="flex h-full min-h-0 flex-col gap-3">
        {/* Fix 2: Clean 2-row Run header card */}
        <Glass className="shrink-0 px-7 py-6">
          <div className="grid gap-3">
            {/* Row 1: File name left + 4 counter chips right */}
            <div className="flex flex-wrap items-center justify-between gap-4">
              <h1 className="min-w-0 flex-1 truncate text-[28px] font-light leading-tight text-ink" title={r?.display_name}>
                {r?.display_name ?? 'Live analysis'}
              </h1>
              <div className="flex shrink-0 items-center gap-3">
                {([
                  ['VERIFIED', s.agreed, 'text-ok-ink'],
                  ['DISPUTED', s.needsReview.length, 'text-warn-ink'],
                  ['QUAR.', s.setAside, 'text-bad-ink'],
                  ['GAPS', s.coverage.done ? s.coverage.flagged : null, 'text-brand-700'],
                ] as const).map(([k, v, c]) => (
                  <div key={k} className="solid flex h-16 w-[112px] flex-col justify-between px-3 py-2">
                    <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">{k}</span>
                    <span className={clsx('mono text-[24px] font-light leading-none', v == null ? 'text-ink-300' : c)}>
                      {v == null ? '—' : <Roll value={v} />}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Row 2: status + trace_id + pages + policy + C6 live badge + Logs / actions */}
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex h-7 items-center">
                <Chip s={s.phase.status === 'done' ? 'ok' : s.phase.status === 'failed' ? 'bad' : s.phase.status === 'cancelled' ? 'idle' : 'live'} mono>
                  {replaying ? 'replay 4×' : s.phase.status}
                </Chip>
              </span>
              <Mono className="inline-flex h-7 items-center text-[13px] text-ink-2">trace_id={r?.check_id ?? '—'}</Mono>
              {s.totalPages != null && (
                <Mono className="inline-flex h-7 items-center text-[13px] text-ink-2">pages {s.pagesRead}/{s.totalPages}</Mono>
              )}
              {r?.reference && !r.reference.policy_included && (
                <span className="inline-flex h-7 items-center">
                  <Chip s="idle" dashed mono tip={r.reference.policy_reason ?? undefined}>policy excluded</Chip>
                </span>
              )}
              <span className="inline-flex h-7 items-center gap-1.5 rounded-chip border border-ok-border bg-ok-bg px-2.5 text-xs font-medium text-ok-ink">
                <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
                <span className="mono">C6 · {s.sealed} events · chain ok</span>
              </span>

              <div className="ml-auto flex items-center gap-2">
                <Btn size="sm" kind="solid" icon={ScrollText} className="h-8" onClick={() => openLogs(null)}>Logs</Btn>
                {s.phase.status === 'done' && !replaying && (
                  <>
                    <Btn
                      size="sm"
                      kind="solid"
                      icon={Play}
                      className="h-8"
                      onClick={() => {
                        setReplayIndex(1);
                        setReplaying(true);
                      }}
                    >
                      Replay 4×
                    </Btn>
                    <Btn size="sm" kind="primary" icon={ArrowUpRight} className="h-8" onClick={() => nav(reviewUrl(id))}>
                      Open results
                    </Btn>
                  </>
                )}
              </div>
            </div>
          </div>
        </Glass>

        {/* Main phase body */}
        <div className="min-h-0 flex-1">
          <AnimatePresence mode="wait">
            {showTree ? (
              <motion.div
                key="phase-b"
                initial={reducedMotion ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={reducedMotion ? undefined : { opacity: 0 }}
                transition={{ duration: reducedMotion ? 0.001 : 0.3 }}
                className="h-full"
              >
                <LiveExecutionTree
                  state={s}
                  run={r}
                  metrics={metrics.data}
                  agents={agents}
                  events={activeEvents}
                  onOpenLogs={(slot) => openLogs(slot)}
                />
              </motion.div>
            ) : (
              <motion.div
                key="phase-a"
                initial={reducedMotion ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={reducedMotion ? undefined : { opacity: 0 }}
                transition={{ duration: reducedMotion ? 0.001 : 0.3 }}
                className="grid h-full min-h-0 grid-cols-[36fr_64fr] gap-4"
              >
                <LiveMap
                  agents={agents}
                  fileName={r?.display_name}
                  onSelectSlot={(slot) => openLogs(slot)}
                />

                <div className="flex min-h-0 flex-col gap-3">
                  <div className="min-h-0 flex-1">
                    <LiveWorkbench
                      agents={spotlightAgents}
                      runId={id}
                      run={r}
                      state={s}
                      events={activeEvents}
                      now={now}
                      onOpenLogs={openLogs}
                    />
                  </div>
                  {(s.phase.status === 'failed' || s.phase.status === 'cancelled') && (
                    <Failure message={r?.error?.message ?? s.phase.message} detail={r?.error?.technical ?? null} />
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Bottom dock */}
        <Glass className="flex items-center gap-6 px-5 py-2.5">
          <span className="mono flex items-center gap-2 text-sm">
            <Clock className="h-4 w-4 text-ink-2" strokeWidth={1.5} aria-hidden />
            {fmtClock(elapsed)}
          </span>
          {s.phase.status === 'queued' && <span className="mono text-sm text-ink-2">queue_position={r?.queue_position ?? '—'}</span>}
          <span className="truncate text-sm text-ink-2" aria-live="polite">
            {s.preparingPolicy ? 'loading bank policy (no events emitted)' : s.phase.message}
          </span>
          {!live.connected && running && !replaying && <span className="text-sm text-warn-ink">reconnecting…</span>}
          <div className="ml-auto flex items-center gap-2">
            {replaying && (
              <Btn size="sm" kind="solid" onClick={() => setReplaying(false)}>
                Stop replay
              </Btn>
            )}
            {running && !replaying && (
              <Btn kind="danger" size="sm" busy={cancel.isPending} onClick={() => window.confirm('Cancel this run?') && cancel.mutate()}>
                Cancel
              </Btn>
            )}
          </div>
        </Glass>
      </div>

      <LiveLogsDrawer
        open={logsOpen}
        events={activeEvents}
        slotFilter={logsSlot}
        running={running}
        onClose={() => setLogsOpen(false)}
      />
    </Scene>
  );
}

// Re-export pure graph metadata/helpers for existing unit tests (tests/studio.test.tsx)
type NodeKey = 'ta' | 'a1' | 'a2' | 'c3' | 'a3' | 'a4' | 'a5' | 'eng' | 'mid' | 'int' | 'c6';
interface NodeDef {
  k: NodeKey;
  slot: string;
  role: string;
  roles: RoleKey[];
  stage?: StageKey;
}
export const NODES: NodeDef[] = [
  { k: 'ta', slot: 'track_a', role: 'Document intelligence', roles: ['reader'], stage: 'read' },
  { k: 'a1', slot: 'a1', role: 'Extractor', roles: ['first'], stage: 'find' },
  { k: 'a2', slot: 'a2', role: 'Blind Verifier', roles: ['second'], stage: 'check' },
  { k: 'c3', slot: 'C3', role: 'Comparator · coverage', roles: ['gap'], stage: 'readers' },
  { k: 'a3', slot: 'a3', role: 'Advocate', roles: ['advocate'] },
  { k: 'a4', slot: 'a4', role: 'Challenger', roles: ['challenger'] },
  { k: 'a5', slot: 'a5', role: 'Adjudicator', roles: ['judge'] },
  { k: 'eng', slot: 'C2·C4·C5', role: 'Comparison engine', roles: ['applicability', 'compare'], stage: 'compare' },
  { k: 'mid', slot: 'mid', role: 'Gap Analyst (A6)', roles: ['drafter'] },
  { k: 'int', slot: 'intents', role: 'Change intents', roles: [], stage: 'changes' },
  { k: 'c6', slot: 'C6', role: 'Audit chain', roles: ['audit'] },
];

export function nodeState(n: NodeDef, s: LiveState): { st: 'idle' | 'active' | 'done' | 'failed' | 'skipped'; reason?: string } {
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

export function particlesFor(e: UiEvent): { from: NodeKey; to: NodeKey; tone: 'g' | 'amber' | 'red' }[] {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  switch (e.kind) {
    case 'find_started': return [{ from: 'ta', to: 'a1', tone: 'g' }];
    case 'first_reader_done': return [{ from: 'ta', to: 'a2', tone: 'g' }];
    case 'quote_checked': return [{ from: d.reader === 'second' ? 'a2' : 'a1', to: 'c3', tone: d.found === false ? 'red' : 'g' }];
    case 'debate_requested': return [{ from: 'c3', to: 'a3', tone: 'amber' }, { from: 'c3', to: 'a4', tone: 'amber' }];
    case 'advocate_done': return [{ from: 'a3', to: 'a5', tone: 'amber' }];
    default: return [];
  }
}
