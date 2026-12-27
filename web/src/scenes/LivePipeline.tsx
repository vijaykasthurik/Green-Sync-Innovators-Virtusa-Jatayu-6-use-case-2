import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowUpRight, Clock, Play, ScrollText, ShieldCheck } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { keys, useCancel, useRun } from '@/api/queries';
import { useAuditS, useMetrics, useObligations, usePagesTable } from '@/api/studio';
import type { UiEvent } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { useRunEvents } from '@/api/useRunEvents';
import { buildAgentRecords } from '@/lib/agentRegistry';
import { fmtClock } from '@/lib/format';
import { commandCenterUrl, reviewUrl } from '@/lib/routes';
import { initialState, reduce, type LiveState, type RoleKey, type StageKey } from '@/lib/runState';
import { PALETTE } from '@/theme/palette';
import { Scene } from '@/shell/Shell';
import { Btn, Chip, Empty, Failure, Glass, Mono, Roll } from '@/ui/kit';
import { LiveExecutionTree } from './LiveExecutionTree';
import { LiveLogsDrawer } from './LiveLogsDrawer';
import { LiveMap } from './LiveMap';
import { LiveLog } from './LiveLog';
import { AgentPanel } from './AgentPanel';
import type { MapId } from '@/lib/agentMap';
import { liveFacts, liveLink } from '@/lib/liveBranches';
import { Facts } from '@/ui/Branches';
import { LiveWorkbench } from './LiveWorkbench';

/** Stored requirements exist only once a check has succeeded. */
const r_status = (r: { status: string } | undefined) => r?.status === 'succeeded';

export default function LivePipeline() {
  const { id = '' } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const reducedMotion = useReducedMotion();
  const run = useRun(id, true);
  const cancel = useCancel(id);
  const { can } = useAuth();
  const finished = Boolean(run.data && ['succeeded', 'failed', 'cancelled'].includes(run.data.status));
  const live = useRunEvents(id, finished);
  const metrics = useMetrics(id, !finished);
  const pagesTable = usePagesTable(id);
  const audit = useAuditS(finished ? id : undefined);

  const [replaying, setReplaying] = useState(false);
  const [replayIndex, setReplayIndex] = useState(0);
  const [postView, setPostView] = useState<'graph' | 'steps'>('graph');
  const [liveView, setLiveView] = useState<'graph' | 'steps'>('steps');
  const initialStepRef = useRef<string | null>(sp.get('step'));
  const wasLiveActiveRef = useRef(false);
  const [holdingDone, setHoldingDone] = useState(false);

  useEffect(() => {
    if (!replaying) return;
    if (replayIndex >= live.events.length) {
      const doneT = window.setTimeout(() => {
        setReplaying(false);
        setPostView('graph');
        if (window.location.search.includes('step=')) {
          window.history.replaceState(null, '', window.location.pathname);
          setSp({}, { replace: true });
        }
      }, 1200);
      return () => window.clearTimeout(doneT);
    }
    const t = window.setTimeout(() => setReplayIndex((i) => Math.min(live.events.length, i + 2)), 140);
    return () => window.clearTimeout(t);
  }, [replaying, replayIndex, live.events.length, setSp]);

  const activeEvents = useMemo(
    () => (replaying ? live.events.slice(0, replayIndex) : live.events),
    [replaying, replayIndex, live.events],
  );

  const s = useMemo(() => {
    if (!replaying) return live.state;
    return reduce(initialState(), activeEvents);
  }, [replaying, live.state, activeEvents]);

  const agents = useMemo(() => buildAgentRecords(s, activeEvents), [s, activeEvents]);

  // Track whether we observed an active live/replay run, then hold 1.2s on completion before switching to graph
  useEffect(() => {
    if (['queued', 'starting', 'running'].includes(s.phase.status) || replaying) {
      wasLiveActiveRef.current = true;
    }
  }, [s.phase.status, replaying]);

  const prevStatusRef = useRef(s.phase.status);
  useEffect(() => {
    const justDone = prevStatusRef.current !== 'done' && s.phase.status === 'done';
    prevStatusRef.current = s.phase.status;
    if (justDone && wasLiveActiveRef.current && !replaying) {
      setHoldingDone(true);
      const t = window.setTimeout(() => {
        setHoldingDone(false);
        setPostView('graph');
        if (window.location.search.includes('step=')) {
          window.history.replaceState(null, '', window.location.pathname);
          setSp({}, { replace: true });
        }
      }, 1200);
      return () => window.clearTimeout(t);
    }
  }, [s.phase.status, replaying, setSp]);

  // 700ms completion hold between intermediate agents (never blocks final graph)
  const [holdingSlot, setHoldingSlot] = useState<string | null>(null);
  const holdTimerRef = useRef<number | null>(null);
  const prevRunningRef = useRef<string[]>([]);
  useEffect(() => {
    if (s.phase.status === 'done' && !replaying) {
      if (holdTimerRef.current != null) {
        window.clearTimeout(holdTimerRef.current);
        holdTimerRef.current = null;
      }
      setHoldingSlot(null);
      return;
    }
    const curRunning = agents.filter((a) => a.status === 'running').map((a) => a.slot);
    const finishedSlot = prevRunningRef.current.find((slot) => {
      const rec = agents.find((a) => a.slot === slot);
      return rec && rec.status === 'completed';
    });
    prevRunningRef.current = curRunning;
    if (finishedSlot && !reducedMotion) {
      setHoldingSlot(finishedSlot);
      if (holdTimerRef.current != null) window.clearTimeout(holdTimerRef.current);
      holdTimerRef.current = window.setTimeout(() => {
        holdTimerRef.current = null;
        setHoldingSlot(null);
      }, 700);
    }
  }, [agents, reducedMotion, s.phase.status, replaying]);

  useEffect(() => () => {
    if (holdTimerRef.current != null) window.clearTimeout(holdTimerRef.current);
  }, []);

  const runningAgents = useMemo(() => agents.filter((a) => a.status === 'running'), [agents]);

  const followAgent = useMemo(() => {
    const failed = agents.find((a) => a.status === 'failed');
    if (failed) return failed;
    if (runningAgents.length) {
      return [...runningAgents].sort((a, b) => {
        const ta = a.startedAt ? Date.parse(a.startedAt) : 0;
        const tb = b.startedAt ? Date.parse(b.startedAt) : 0;
        return tb - ta;
      })[0] ?? null;
    }
    if (holdingSlot) {
      return agents.find((a) => a.slot === holdingSlot) ?? null;
    }
    if (s.phase.status === 'done') {
      const completed = agents.filter((a) => a.status === 'completed');
      return completed[completed.length - 1] ?? agents[0] ?? null;
    }
    return null;
  }, [agents, runningAgents, holdingSlot, s.phase.status]);

  const stepParam = sp.get('step');
  const pinnedAgent = useMemo(() => {
    if (!stepParam) return null;
    return (
      agents.find(
        (a) => a.slot.toLowerCase() === stepParam.toLowerCase() && a.status !== 'pending' && a.status !== 'skipped',
      ) ?? null
    );
  }, [agents, stepParam]);

  const shownAgent = pinnedAgent ?? followAgent;
  const following = !pinnedAgent;

  const focusStep = (slot: string) => setSp({ step: slot }, { replace: true });
  // A node opened on the map. Reading has its own page view; every other node has a panel.
  const picked = sp.get('node') as MapId | null;
  const pickNode = (node: MapId) => setSp(node === 'ingest' ? { step: 'ingest' } : { node }, { replace: true });
  const obligations = useObligations(r_status(run.data) ? id : undefined, run.data?.status);
  const followLive = () => setSp({}, { replace: true });

  useEffect(() => {
    if (s.phase.status === 'done' || s.phase.status === 'failed' || s.phase.status === 'cancelled') {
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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable) return;
      if (e.key === 'f' || e.key === 'F') {
        setSp({}, { replace: true });
      } else if (e.key === 'l' || e.key === 'L') {
        setLogsSlot(shownAgent?.slot ?? null);
        setLogsOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [setSp, shownAgent?.slot]);

  const r = run.data;
  // The events say when it started and ended; where they do not, the run's own record may.
  const startedAt = s.phase.startedAt ?? r?.started_at;
  const endedAt = s.phase.endedAt ?? r?.finished_at;
  const over = ['done', 'failed', 'cancelled'].includes(s.phase.status);
  const elapsed = startedAt && (endedAt || !over) ? ((endedAt ? Date.parse(endedAt) : now) - Date.parse(startedAt)) / 1000 : null;
  const running = ['queued', 'starting', 'running'].includes(s.phase.status) || replaying;
  const isDoneView = s.phase.status === 'done' && !replaying && !holdingDone && !holdingSlot;
  const view = isDoneView ? postView : liveView;
  const showTree = view === 'graph';
  // Said only once the record has been checked, never assumed.
  const chain = audit.data?.verified;
  const chainWord = chain === true ? 'chain ok' : chain === false ? 'chain broken' : finished && audit.isError ? 'chain check failed' : 'chain not checked yet';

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

  const pagesTotal = s.totalPages ?? pagesTable.data?.total ?? r?.pages ?? null;
  const pagesDone = Math.max(s.pagesRead, pagesTable.data?.done ?? 0);
  const verifiedVal = metrics.data?.verified ?? s.agreed;
  const disputedVal = metrics.data?.disputed ?? (s.analysisDone || s.needsReview.length > 0 ? s.needsReview.length : null);
  const quarVal = metrics.data?.quarantined ?? (s.analysisDone || s.setAside > 0 ? s.setAside : null);
  const gapsVal = metrics.data?.coverage_flags ?? (s.coverage.done ? s.coverage.flagged : null);

  return (
    <Scene fixed={showTree}>
      <div className={clsx('flex min-h-0 flex-col gap-3', showTree && 'h-full')}>
        {/* Fix 2: Clean 2-row Run header card */}
        <Glass className="shrink-0 rounded-2xl border-slate-200/90 bg-white/95 px-7 py-6 shadow-[0_1px_3px_rgba(15,23,42,0.05),0_10px_28px_-14px_rgba(31,46,74,0.12)]">
          <div className="grid gap-3">
            {/* Row 1: File name left + 4 counter chips right */}
            <div className="flex flex-wrap items-center justify-between gap-4">
              <h1 className="min-w-[280px] flex-1 truncate text-[28px] font-light leading-tight text-ink" title={r?.display_name}>
                {r?.display_name ?? 'Live analysis'}
              </h1>
              <div className="flex shrink-0 items-center gap-3">
                {([
                  ['VERIFIED', verifiedVal, 'text-ok-ink', 'border-emerald-200/80 bg-[#EDF3F0]/55'],
                  ['DISPUTED', disputedVal, 'text-warn-ink', 'border-amber-200/80 bg-[#F6F2EB]/65'],
                  ['QUAR.', quarVal, 'text-bad-ink', 'border-rose-200/80 bg-[#F8EEEE]/65'],
                  ['GAPS', gapsVal, 'text-pine', 'border-slate-200 bg-slate-50/90'],
                ] as const).map(([k, v, c, tint]) => (
                  <div key={k} className={clsx('flex h-16 w-[112px] flex-col justify-between rounded-xl border px-3 py-2 shadow-[0_1px_2px_rgba(15,23,42,0.04)]', tint)}>
                    <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">{k}</span>
                    <span className={clsx('mono text-[24px] font-light leading-none', v == null ? 'text-ink-3' : c)}>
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
              {pagesTotal != null && (
                <Mono className="inline-flex h-7 items-center text-[13px] text-ink-2">pages {pagesDone}/{pagesTotal}</Mono>
              )}
              {r?.reference && !r.reference.policy_included && (
                <span className="inline-flex h-7 items-center">
                  <Chip s="idle" dashed mono tip={r.reference.policy_reason ?? undefined}>policy excluded</Chip>
                </span>
              )}
              {r?.reference?.rules_reason && (
                <span className="inline-flex h-7 items-center">
                  <Chip s="warn" dashed mono tip={r.reference.rules_reason}>no live rules</Chip>
                </span>
              )}
              <span className={clsx('inline-flex h-7 items-center gap-1.5 rounded-chip border px-2.5 text-xs font-medium', chain === true ? 'border-ok-ink bg-ok-bg text-ok-ink' : chain === false ? 'border-bad-ink bg-bad-bg text-bad-ink' : 'border-foam bg-white text-ink-2')}>
                <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
                <span className="mono">C6 · {s.sealed} events · {chainWord}</span>
              </span>

              <div className="ml-auto flex items-center gap-2">
                <div role="group" aria-label="How the run is shown" className="inline-flex rounded-chip border border-foam bg-white p-0.5">
                  {(['graph', 'steps'] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      aria-pressed={view === m}
                      onClick={() => (isDoneView ? setPostView(m) : setLiveView(m))}
                      className={clsx('rounded-[4px] px-3 py-1 text-xs font-medium', view === m ? 'bg-pine text-ivory-light' : 'text-ink-2 hover:text-ink')}
                    >
                      {m === 'graph' ? 'Graph' : 'Steps'}
                    </button>
                  ))}
                </div>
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

          {/* Agent hue legend (used in the run view, the flow, and nowhere else) */}
          <div data-agent-legend="true" className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-slate-200/75 pt-2.5 text-[11px] text-[#343A40]">
            <span className="font-semibold uppercase tracking-[0.07em] text-[#6C747C]">Agents</span>
            {(Object.entries(PALETTE.agents) as [keyof typeof PALETTE.agents, (typeof PALETTE.agents)['a1']][]).map(([key, ag]) => (
              <span key={key} data-agent-swatch={key} className="inline-flex items-center gap-1.5 font-medium">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: ag.light }} aria-hidden />
                <span style={{ color: ag.light }}>{ag.label}</span>
              </span>
            ))}
          </div>
        </Glass>

        {/* Reduced-motion accessible parallel event log surfaced inline as main view */}
        {reducedMotion && (
          <section
            aria-label="Accessible live event log"
            data-reduced-motion-log="true"
            className="on-dark rounded-card border border-ink-500 bg-ink-900 p-4 text-ivory-light"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="label !text-foam">Live event log (reduced motion mode)</span>
              <span className="mono text-xs text-foam">{activeEvents.length} events</span>
            </div>
            <div role="log" aria-live="polite" aria-label="Live event log" tabIndex={0} className="scroll-panel mono max-h-[260px] space-y-1 text-xs">
              {activeEvents.length === 0 ? (
                <div className="text-foam">Backend is quiet — no events received yet.</div>
              ) : (
                activeEvents.map((ev) => (
                  <div key={ev.seq} className="border-b border-ink-600 py-1 text-ivory-light">
                    <span className="text-foam">#{ev.seq}</span>{' '}
                    <span className="text-yellow">{ev.stage}</span>{' '}
                    <span>{ev.message}</span>
                  </div>
                ))
              )}
            </div>
          </section>
        )}

        {/* Incomplete extraction / failed pages notice */}
        {s.failedPages.length > 0 && (
          <div role="status" className="mb-3 rounded-[10px] border border-warn-border bg-warn-bg/50 px-4 py-2.5 text-sm text-ink">
            <span className="font-medium">
              Extraction incomplete — {s.failedPages.length} page{s.failedPages.length === 1 ? '' : 's'} could not be read
            </span>
            {s.clauses !== null && (
              <span className="text-ink-2">{` (${s.clauses} clauses extracted from readable pages; rules from this run cannot reach live)`}</span>
            )}
            <ul className="mt-1 list-disc pl-5 text-xs text-ink-2">
              {s.failedPages.map((fp) => (
                <li key={fp.page}>{`Page ${fp.page}: ${fp.reason}`}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Main phase body */}
        <div className="relative min-h-0 flex-1">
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
                  auditText={`${s.sealed} events · ${chainWord}`}
                  initialNodeId={finished ? initialStepRef.current : null}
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
                className="grid min-h-0 grid-cols-1 items-stretch gap-4 lg:grid-cols-[minmax(0,30fr)_minmax(0,70fr)] xl:grid-cols-[minmax(0,36fr)_minmax(0,64fr)]"
              >
                <div className="flex min-h-0 min-w-0 flex-col gap-4">
                  <LiveMap state={s} events={activeEvents} picked={picked ?? (stepParam === 'ingest' ? 'ingest' : null)} onPick={pickNode} />
                  <LiveLog events={activeEvents} notes={live.notes} running={running} />
                </div>

                <div className="flex h-full min-h-0 min-w-0 flex-col gap-3">
                  {/* A step someone opened: what it was given, made and took, above its own working. */}
                  {!picked && !following && shownAgent && liveFacts(shownAgent.slot, agents, s) && (
                    <section aria-label="About this step" className="rounded-card border border-foam bg-white px-4 pt-3">
                      <Facts
                        facts={liveFacts(shownAgent.slot, agents, s)}
                        link={liveLink(shownAgent.slot, id, r?.status === 'succeeded')}
                      />
                    </section>
                  )}
                  {picked ? (
                    <AgentPanel id={picked} state={s} events={activeEvents} obligations={obligations.data ?? []} onClose={followLive} />
                  ) : (
                  <LiveWorkbench
                    agent={shownAgent}
                    runningAgents={runningAgents}
                    following={following}
                    runId={id}
                    run={r}
                    state={s}
                    events={activeEvents}
                    now={now}
                    onSelectSlot={focusStep}
                    onFollowLive={followLive}
                    onOpenLogs={openLogs}
                  />
                  )}
                  {(s.phase.status === 'failed' || s.phase.status === 'cancelled') && (
                    <div className="space-y-2">
                      <Failure message={r?.error?.message ?? s.phase.message} detail={r?.error?.technical ?? null} />
                      {(pagesDone > 0 || s.clauses != null || s.agreed != null) && (
                        <div className="rounded-[10px] border border-[#889098]/50 bg-white px-4 py-2.5 text-xs text-[#343A40]">
                          <span className="font-medium text-[#1F2E4A]">Still produced before stopping:</span>{' '}
                          {[
                            pagesDone > 0 ? `${pagesDone}${pagesTotal ? ` of ${pagesTotal}` : ''} pages read` : null,
                            s.clauses != null ? `${s.clauses} clauses segmented` : null,
                            s.firstCount != null ? `A1 found ${s.firstCount}` : null,
                            s.secondCount != null ? `A2 found ${s.secondCount}` : null,
                            s.agreed != null ? `${s.agreed} verified` : null,
                          ].filter(Boolean).join(' · ')}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Bottom dock */}
        <Glass className="mt-4 flex items-center gap-6 rounded-2xl border-slate-200/90 bg-white/95 px-5 py-3 shadow-sm">
          <span className="mono flex items-center gap-2 text-sm">
            <Clock className="h-4 w-4 text-ink-2" strokeWidth={1.5} aria-hidden />
            {elapsed === null ? 'time not known' : fmtClock(elapsed)}
          </span>
          {s.phase.status === 'queued' && <span className="mono text-sm text-ink-2">queue_position={r?.queue_position ?? '—'}</span>}
          <span className="truncate text-sm text-ink-2" aria-live="polite">
            {s.preparingPolicy ? 'Reading the bank’s policy' : s.phase.message}
          </span>
          {!live.connected && running && !replaying && <span className="text-sm text-warn-ink">reconnecting…</span>}
          <div className="ml-auto flex items-center gap-2">
            {replaying && (
              <Btn size="sm" kind="solid" onClick={() => setReplaying(false)}>
                Stop replay
              </Btn>
            )}
            {running && !replaying && can('start_run') && (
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
  if (states.includes('working')) {
    return s.analysisDone ? { st: 'idle', reason: 'no result' } : { st: 'active' };
  }
  if (n.stage && s.stages[n.stage].status === 'active') {
    return s.analysisDone ? { st: 'idle', reason: 'no result' } : { st: 'active' };
  }
  if (states.includes('done') || (n.stage && s.stages[n.stage].status === 'done')) return { st: 'done' };
  return { st: 'idle', reason: s.analysisDone ? 'no result' : undefined };
}

export function particlesFor(e: UiEvent): { from: NodeKey; to: NodeKey; tone: 'g' | 'amber' | 'red' }[] {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  switch (e.kind) {
    case 'find_started': return [{ from: 'ta', to: 'a1', tone: 'g' }, { from: 'ta', to: 'a2', tone: 'g' }];
    case 'quote_checked': return [{ from: d.reader === 'second' ? 'a2' : 'a1', to: 'c3', tone: d.found === false ? 'red' : 'g' }];
    case 'debate_requested': return [{ from: 'c3', to: 'a3', tone: 'amber' }, { from: 'c3', to: 'a4', tone: 'amber' }];
    case 'advocate_done': return [{ from: 'a3', to: 'a5', tone: 'amber' }];
    default: return [];
  }
}
