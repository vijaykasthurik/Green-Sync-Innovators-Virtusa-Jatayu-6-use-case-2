import { ShieldAlert, ShieldCheck } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { useAudit, useRuns } from '@/api/queries';
import { Card, EmptyState, ErrorCard, LoadingBlock, PageHeader, Pill } from '@/components/ui';
import { fmtDateTime, fmtTime } from '@/lib/format';

function RunPicker({ current }: { current?: string }) {
  const runs = useRuns({ page_size: 100 });
  const nav = useNavigate();
  return (
    <div>
      <label htmlFor="audit-run" className="mb-1 block text-sm font-medium text-ink-900">Check</label>
      <select
        id="audit-run"
        value={current ?? ''}
        onChange={(e) => e.target.value && nav(`/runs/${e.target.value}/audit`)}
        className="h-10 w-full max-w-md rounded-lg border border-line bg-white px-3"
      >
        <option value="">Choose a check…</option>
        {runs.data?.items.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {r.display_name} — {fmtDateTime(r.created_at)}
          </option>
        ))}
      </select>
    </div>
  );
}

export default function Audit() {
  const { id } = useParams();
  const a = useAudit(id);
  return (
    <div>
      <PageHeader title="Audit record" subtitle="Every step of a check is sealed in a tamper-evident chain. People’s actions are logged separately." />
      <div className="mb-6"><RunPicker current={id} /></div>
      {!id && <EmptyState title="Choose a check to see its audit record." />}
      {id && a.isLoading && <LoadingBlock label="Verifying the record" />}
      {id && a.isError && <ErrorCard message={a.error.message} onRetry={() => void a.refetch()} />}
      {a.data && (
        <div className="space-y-6">
          <Card className={`flex items-start gap-4 p-5 ${a.data.verified === false ? 'border-danger/30 bg-danger-bg' : a.data.verified ? 'border-success/20 bg-success-bg' : ''}`}>
            {a.data.verified === false ? <ShieldAlert className="h-7 w-7 text-danger" aria-hidden /> : <ShieldCheck className={`h-7 w-7 ${a.data.verified ? 'text-success' : 'text-ink-500'}`} aria-hidden />}
            <div>
              <p className="text-lg font-semibold text-ink-900">{a.data.verified_label}</p>
              <p className="text-sm text-ink-700">
                {a.data.event_count} sealed steps.
                {a.data.verified === false && a.data.break_at_seq !== null ? ` Everything after entry ${a.data.break_at_seq} cannot be trusted.` : ''}
              </p>
            </div>
          </Card>

          <Card className="overflow-x-auto">
            <h2 className="px-5 pt-5 text-lg font-semibold">People’s actions</h2>
            {a.data.user_actions.length === 0 ? (
              <p className="px-5 py-4 text-sm text-ink-500">No actions recorded for this check.</p>
            ) : (
              <table className="mt-3 w-full min-w-[600px] text-left text-sm">
                <thead className="bg-subtle text-ink-500">
                  <tr><th className="px-5 py-2.5 font-medium">When</th><th className="px-5 py-2.5 font-medium">Who</th><th className="px-5 py-2.5 font-medium">Action</th><th className="px-5 py-2.5 font-medium">Details</th></tr>
                </thead>
                <tbody>
                  {a.data.user_actions.map((u, i) => (
                    <tr key={i} className="border-t border-line">
                      <td className="px-5 py-2.5 text-ink-700">{fmtDateTime(u.ts)}</td>
                      <td className="px-5 py-2.5 text-ink-900">{u.user}</td>
                      <td className="px-5 py-2.5 capitalize text-ink-700">{u.action.replace(/_/g, ' ')}</td>
                      <td className="px-5 py-2.5 text-ink-700">{u.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="px-5 py-3 text-sm text-ink-500">
              Action log: {a.data.user_actions_verified ? 'complete and untampered' : 'integrity check failed — contact your administrator'}.
            </p>
          </Card>

          <Card className="overflow-x-auto">
            <h2 className="px-5 pt-5 text-lg font-semibold">Timeline</h2>
            {!a.data.available ? (
              <p className="px-5 py-4 text-sm text-ink-500">{a.data.verified_label}</p>
            ) : (
              <ol className="mt-3 max-h-[640px] overflow-y-auto">
                {a.data.events.map((e) => (
                  <li key={e.seq} className={`grid grid-cols-[56px_88px_170px_1fr_auto] items-center gap-3 border-t border-line px-5 py-2 text-sm ${a.data?.break_at_seq === e.seq ? 'bg-danger-bg' : ''}`}>
                    <span className="num text-ink-500">#{e.seq}</span>
                    <span className="num text-ink-500">{fmtTime(e.ts)}</span>
                    <span className="truncate font-medium text-ink-900">{e.who}</span>
                    <span className="truncate text-ink-700" title={e.what}>{e.what}</span>
                    <Pill tone="neutral" icon={null} tip={`Seal ${e.seal}`}><span className="font-mono text-xs">{e.seal.slice(0, 8)}</span></Pill>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
