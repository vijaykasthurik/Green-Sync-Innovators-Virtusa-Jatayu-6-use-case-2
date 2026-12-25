import { Link } from 'react-router-dom';
import { useRulePaths, useRules, useRuns } from '@/api/queries';
import { fmtDateTime } from '@/lib/format';
import { liveUrl, reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { RulePathBranches } from '@/ui/branchViews';
import { Card, Facts, Go, Group, Page } from '@/ui/home';
import { Chip, NOT_REPORTED } from '@/ui/kit';

const TONE = { succeeded: 'ok', failed: 'bad', running: 'live', starting: 'live', queued: 'idle', cancelled: 'idle' } as const;

/** Home for a role that only reads: what was checked, and which rules are in force. */
export default function ViewerHome() {
  const runs = useRuns({ page_size: 100 }, true);
  const rules = useRules();
  const paths = useRulePaths();
  const moving = paths.data?.items?.filter((p) => p.status !== 'live' || (p.share ?? 100) < 100);
  const cut = runs.data && runs.data.total > runs.data.items.length;

  return (
    <Scene>
      <Page
        title="Circular checks and rules"
        lead="You can read every check, its evidence and its audit trail. Your role does not change anything."
        action={<Link to="/dashboard" className="text-sm font-medium text-ink underline underline-offset-2">See the rollout</Link>}
      >
        <Group title="Checks" note={cut && `Showing the newest ${runs.data?.items.length} of ${runs.data?.total}.`} items={runs.data?.items} query={runs} loading="Loading checks" empty="No circular has been checked yet." first={8}>
          {(r) => (
            <Card key={r.run_id} className="flex flex-wrap items-center justify-between gap-4">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="truncate font-medium text-ink">{r.display_name}</span>
                  <Chip s={TONE[r.status]}>{r.status_label}</Chip>
                </div>
                <Facts items={[`Started by ${r.created_by}`, fmtDateTime(r.created_at)]} />
              </div>
              <Go to={r.status === 'succeeded' ? reviewUrl(r.run_id) : liveUrl(r.run_id)} label={`Open ${r.display_name}`}>Open</Go>
            </Card>
          )}
        </Group>

        <Group title="Rules in the store" items={rules.data?.items} query={rules} loading="Loading rules" empty="The rule store holds no rules." first={8}>
          {(r) => (
            <Card key={r.rule_id}>
              <p className="font-medium text-ink">{r.rule_id}</p>
              <p className="mt-1 text-sm text-ink-2">{r.subject ?? NOT_REPORTED}</p>
              <p className="mt-1 text-sm text-ink-2">
                {r.live_version != null
                  ? `v${r.live_version} is live${r.live_share != null ? ` for ${r.live_share}% of customers` : ''}`
                  : 'No version is live'}
                {r.latest_version !== r.live_version && ` · newest is v${r.latest_version} (${r.latest_status})`}
              </p>
            </Card>
          )}
        </Group>

        {(moving?.length ?? 0) > 0 && (
          <Group title="Versions on their way" items={moving} query={paths} loading="Loading rule versions" empty="" first={3}>
            {(p) => (
              <Card key={`${p.rule_id}:${p.version}`}>
                <p className="mb-6 font-medium text-ink">{p.rule_id} v{p.version}</p>
                <RulePathBranches path={p} />
              </Card>
            )}
          </Group>
        )}
      </Page>
    </Scene>
  );
}
