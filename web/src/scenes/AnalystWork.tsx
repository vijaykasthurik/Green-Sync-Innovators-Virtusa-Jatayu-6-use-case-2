import type { Gate2WaitingItem, RunSummary } from '@/api/types';
import { useAllChanges, useRulePaths, useRuns } from '@/api/queries';
import { useAuth } from '@/auth/AuthContext';
import { fmtDateTime, plural } from '@/lib/format';
import { liveUrl, reviewUrl } from '@/lib/routes';
import { useGate2Waiting } from '@/scenes/SignGate2Page';
import { RulePathBranches } from '@/ui/branchViews';
import { Card, Facts, Go, Group, Page } from '@/ui/home';
import { Chip } from '@/ui/kit';

const TONE = { succeeded: 'ok', failed: 'bad', running: 'live', starting: 'live', queued: 'idle', cancelled: 'idle' } as const;

interface Task {
  key: string;
  what: string;
  why: string;
  to: string;
  go: string;
}

/** What an analyst can do next about a version they wrote. null: it waits on someone else. */
function draftTask(it: Gate2WaitingItem): Task | null {
  const name = `${it.rule_id} v${it.version}`;
  const no = it.gate2.signatures?.find((s) => s.decision === 'reject');
  if (no) return { key: name, what: `${name} was rejected`, why: `${no.actor_name}: “${no.reason || 'no reason recorded'}”`, to: '/drafts', go: 'Open drafts' };
  if (it.backtest_refused) return { key: name, what: `The backtest of ${name} gave no result`, why: it.backtest_refused, to: '/drafts', go: 'Open drafts' };
  if (!it.has_backtest) return { key: name, what: `Run the backtest of ${name}`, why: 'Its signers will see that it was not backtested.', to: '/drafts', go: 'Open drafts' };
  return null;
}

function produced(r: RunSummary): (string | null)[] {
  if (r.status !== 'succeeded') return [r.error?.message ?? null];
  const c = r.counts;
  if (!c) return ['What it produced was not reported'];
  return [
    plural(c.requirements, 'requirement'),
    `${c.needs_review} to review`,
    plural(c.mismatches, 'difference'),
    plural(c.changes, 'suggested change'),
    c.changes ? `${c.changes_pending} undecided` : null,
  ];
}

/** An analyst's first screen: what waits on them, what their checks produced, where their drafts stand. */
export function AnalystWork() {
  const { user } = useAuth();
  const runs = useRuns({ page_size: 100 }, true);
  const changes = useAllChanges();
  const waiting = useGate2Waiting();
  const paths = useRulePaths();

  const mine = runs.data?.items.filter((r) => r.created_by_me);
  const cut = runs.data && runs.data.total > runs.data.items.length;
  const drafts = paths.data?.items?.filter((p) => p.created_by_me && p.current !== 'rollback');
  const tasks: Task[] | undefined =
    changes.data?.items && waiting.data?.items
      ? [
          ...changes.data.items
            .filter((c) => c.run_by_me && c.draft?.state === 'offered' && c.draft.can_create)
            .map((c) => ({
              key: `${c.run_id}:${c.change.id}`,
              what: `Create the rule draft for ${c.change.target}`,
              why: `The change was accepted. ${c.run_name}`,
              to: `${reviewUrl(c.run_id, 'changes')}#${c.change.id}`,
              go: 'Open the change',
            })),
          ...waiting.data.items.filter((it) => it.created_by === user?.id).map(draftTask).filter((t): t is Task => t !== null),
        ]
      : undefined;
  const taskQuery = {
    isLoading: changes.isLoading || waiting.isLoading,
    isError: changes.isError || waiting.isError,
    error: changes.error ?? waiting.error,
    refetch: () => Promise.all([changes.refetch(), waiting.refetch()]),
  };

  return (
    <Page
      title="What needs you now"
      lead={tasks && (tasks.length ? `${plural(tasks.length, 'thing')} ${tasks.length === 1 ? 'waits' : 'wait'} on you.` : 'Nothing waits on you.')}
    >
      <Group title="Waiting on you" items={tasks} query={taskQuery} loading="Loading what waits on you" empty="Nothing here. Accepted changes and unfinished drafts appear in this list.">
        {(t) => (
          <Card key={t.key} className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0 flex-1">
              <p className="font-medium text-ink">{t.what}</p>
              <p className="mt-1 text-sm text-ink-2">{t.why}</p>
            </div>
            <Go to={t.to}>{t.go}</Go>
          </Card>
        )}
      </Group>

      <Group
        title="Your checks"
        note={cut && `Looked through the newest ${runs.data?.items.length} of ${runs.data?.total} checks. Older ones are not counted.`}
        items={mine}
        query={runs}
        loading="Loading your checks"
        empty="You have not checked a circular yet."
        first={5}
      >
        {(r) => (
          <Card key={r.run_id} className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="truncate font-medium text-ink">{r.display_name}</span>
                <Chip s={TONE[r.status]}>{r.status_label}</Chip>
                <span className="text-xs text-ink-2">{fmtDateTime(r.created_at)}</span>
              </div>
              <Facts items={produced(r)} />
            </div>
            <Go to={r.status === 'succeeded' ? reviewUrl(r.run_id) : liveUrl(r.run_id)} label={`Open ${r.display_name}`}>Open</Go>
          </Card>
        )}
      </Group>

      <Group title="Your rule drafts" items={drafts} query={paths} loading="Loading your drafts" empty="You have not drafted a rule." first={3}>
        {(p) => (
          <Card key={`${p.rule_id}:${p.version}`}>
            <p className="font-medium text-ink">{p.rule_id} v{p.version}</p>
            {p.subject && <p className="mb-6 mt-1 text-sm text-ink-2">{p.subject}</p>}
            <RulePathBranches path={p} />
          </Card>
        )}
      </Group>
    </Page>
  );
}
