import { useAllChanges } from '@/api/queries';
import type { ChangeRow } from '@/api/types';
import { plural } from '@/lib/format';
import { humanLabel } from '@/lib/labels';
import { reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { Card, Facts, Go, Group, Page } from '@/ui/home';

function Row({ row }: { row: ChangeRow }) {
  const c = row.change;
  const where = `${reviewUrl(row.run_id, 'changes')}#${c.id}`;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <p className="font-medium text-ink">{c.title}</p>
          <Facts items={[humanLabel(c.type_label).label, c.target, row.run_name, `started by ${row.run_by_me ? 'you' : row.run_by || 'someone not recorded'}`]} />
        </div>
        <Go to={where} main={c.can_decide} label={`${c.can_decide ? 'Decide' : 'Read'} ${c.id} from ${row.run_name}`}>
          {c.can_decide ? 'Decide' : 'Read'}
        </Go>
      </div>
      {c.evidence_quote && <blockquote className="mt-3 max-w-prose text-sm text-ink">“{c.evidence_quote}”</blockquote>}
      {!c.can_decide && (
        <p className="mt-3 rounded-chip bg-ivory-medium px-3 py-2 text-sm text-ink">
          You may not decide this one. {c.cannot_decide_reason ?? 'The reason was not reported.'}
        </p>
      )}
    </Card>
  );
}

export default function ApproverHome() {
  const q = useAllChanges();
  const open = q.data?.items?.filter((r) => r.change.needs_approval && r.change.history.length === 0);
  const yours = open?.filter((r) => r.change.can_decide);
  const notYours = open?.filter((r) => !r.change.can_decide);
  const unreadable = q.data?.unreadable ?? [];

  return (
    <Scene>
      <Page
        title="Changes waiting for review"
        lead={yours && (yours.length ? `${plural(yours.length, 'change')} ${yours.length === 1 ? 'waits' : 'wait'} for your decision.` : 'No change waits for your decision.')}
      >
        {unreadable.length > 0 && (
          <p role="alert" className="rounded-card border border-bad-ink bg-bad-bg px-4 py-3 text-sm text-bad-ink">
            The result of {unreadable.map((r) => r.display_name).join(', ')} could not be read, so its changes are missing here.
          </p>
        )}
        <Group title="Ready for your decision" note="Oldest first, across every finished check." items={yours} query={q} loading="Loading changes" empty="No finished check has a change you can decide.">
          {(r) => <Row key={`${r.run_id}:${r.change.id}`} row={r} />}
        </Group>
        {(notYours?.length ?? 0) > 0 && (
          <Group title="For another approver" items={notYours} query={q} loading="Loading changes" empty="" first={5}>
            {(r) => <Row key={`${r.run_id}:${r.change.id}`} row={r} />}
          </Group>
        )}
      </Page>
    </Scene>
  );
}
