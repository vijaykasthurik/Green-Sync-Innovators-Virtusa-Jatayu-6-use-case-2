import clsx from 'clsx';
import { AnimatePresence, motion } from 'framer-motion';
import { ArrowRight, CheckCircle2, Hourglass, Radio } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { keys, useCancel, useRun } from '@/api/queries';
import { useRunEvents } from '@/api/useRunEvents';
import {
  CompareDiagram,
  DebateRows,
  LiveChanges,
  LiveRequirements,
  PageGrid,
  PipelineRibbon,
  ReaderCounters,
  RolesPanel,
  StatusDock,
} from '@/components/run/Live';
import { Button, Card, CopyButton, ErrorCard, LoadingBlock, Pill } from '@/components/ui';
import { currentStage, STAGES, type LiveState, type StageKey } from '@/lib/runState';
import { STAGE_HINT, STAGE_LABEL } from '@/lib/vocab';

function StageDetail({ stage, state }: { stage: StageKey; state: LiveState }) {
  switch (stage) {
    case 'read':
      return <PageGrid state={state} />;
    case 'find':
    case 'check':
      return <LiveRequirements state={state} />;
    case 'readers':
      return <ReaderCounters state={state} />;
    case 'opinion':
      return <DebateRows state={state} />;
    case 'compare':
      return <CompareDiagram state={state} />;
    case 'changes':
      return <LiveChanges state={state} />;
  }
}

export default function LiveRun() {
  const { id = '' } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const run = useRun(id, true);
  const live = useRunEvents(id);
  const cancel = useCancel(id);
  const [pinned, setPinned] = useState<StageKey | null>(null);
  const { state } = live;
  const follow = currentStage(state) ?? 'read';
  const shown = pinned ?? follow;
  const finished = state.phase.status === 'done';
  const stopped = state.phase.status === 'failed' || state.phase.status === 'cancelled';

  useEffect(() => {
    if (live.ended) void qc.invalidateQueries({ queryKey: keys.run(id) });
  }, [live.ended, id, qc]);

  if (run.isLoading) return <LoadingBlock label="Loading the check" />;
  if (run.isError) return <ErrorCard message={run.error.message} onRetry={() => void run.refetch()} />;
  const r = run.data;
  if (!r) return null;

  return (
    <div className="pb-16">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm text-ink-500">
            {finished ? <CheckCircle2 className="h-4 w-4 text-success" aria-hidden /> : stopped ? null : <Radio className="h-4 w-4 animate-pulse text-accent" aria-hidden />}
            {finished ? 'Check complete' : stopped ? (state.phase.status === 'cancelled' ? 'Check cancelled' : 'Check stopped') : 'Live check'}
            <span aria-hidden>·</span> Check ID <span className="font-mono text-ink-700">{r.check_id}</span>
            <CopyButton value={r.check_id} label="Copy Check ID" />
          </div>
          <h1 className="mt-1 truncate text-xl font-semibold" title={r.display_name}>
            {r.display_name}
          </h1>
        </div>
        {finished && (
          <Button variant="primary" icon={ArrowRight} onClick={() => nav(`/runs/${id}`)}>
            View results
          </Button>
        )}
      </div>

      {!r.reference.policy_included && (
        <div className="mb-4 rounded-lg border border-dashed border-line bg-subtle px-4 py-2.5 text-sm text-ink-700">
          Bank policy not included in this check — {r.reference.policy_reason}. Comparisons with the policy will show “Not checked”.
        </div>
      )}

      <PipelineRibbon state={state} />

      <AnimatePresence>
        {finished && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }} className="mt-4">
            <Card className="flex flex-wrap items-center gap-4 border-success/20 bg-success-bg p-4">
              <CheckCircle2 className="h-6 w-6 text-success" aria-hidden />
              <div className="flex-1">
                <p className="font-medium text-ink-900">All stages finished.</p>
                <p className="text-sm text-ink-700">
                  {r.counts
                    ? `${r.counts.requirements} requirements · ${r.counts.needs_review} need your review · ${r.counts.changes} suggested changes`
                    : 'Preparing the results…'}
                </p>
              </div>
              <Link to={`/runs/${id}`} className="font-medium text-accent hover:underline">
                View results
              </Link>
            </Card>
          </motion.div>
        )}
      </AnimatePresence>
      {stopped && (
        <div className="mt-4">
          <ErrorCard
            message={r.error?.message ?? state.phase.message}
            technical={r.error?.technical ?? null}
            onRetry={state.phase.status === 'failed' ? () => nav('/new') : undefined}
          />
        </div>
      )}
      {state.phase.status === 'queued' && (
        <Card className="mt-4 flex items-center gap-3 p-4">
          <Hourglass className="h-5 w-5 text-ink-500" aria-hidden />
          <p className="text-ink-700">
            Waiting to start{r.queue_position ? ` — position ${r.queue_position} in line` : ''}. Checks run one at a time.
          </p>
        </Card>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="min-h-[360px] p-5 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">{STAGE_LABEL[shown]}</h2>
              <p className="text-sm text-ink-500">{STAGE_HINT[shown]}</p>
            </div>
            <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Show stage">
              {STAGES.filter((k) => state.stages[k].status !== 'waiting').map((k) => (
                <button
                  key={k}
                  role="tab"
                  aria-selected={shown === k}
                  onClick={() => setPinned(k === follow ? null : k)}
                  className={clsx('rounded-md px-2 py-1 text-sm', shown === k ? 'bg-accent-soft font-medium text-accent' : 'text-ink-500 hover:bg-subtle')}
                >
                  {STAGES.indexOf(k) + 1}
                </button>
              ))}
              {pinned && (
                <Pill tone="neutral" icon={null} className="ml-1 cursor-pointer" tip="Return to the stage that is running now">
                  <button type="button" onClick={() => setPinned(null)}>Follow live</button>
                </Pill>
              )}
            </div>
          </div>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={shown} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.2, ease: 'easeOut' }}>
              {state.stages[shown].status === 'skipped' ? (
                <p className="text-ink-500">Skipped — {state.stages[shown].reason}</p>
              ) : (
                <StageDetail stage={shown} state={state} />
              )}
            </motion.div>
          </AnimatePresence>
        </Card>
        <RolesPanel state={state} />
      </div>

      <StatusDock
        state={state}
        events={live.events}
        queuePosition={r.queue_position}
        connected={live.connected}
        cancelling={cancel.isPending}
        onCancel={() => {
          if (window.confirm('Cancel this check? Work done so far is kept in the record.')) cancel.mutate();
        }}
      />
    </div>
  );
}
