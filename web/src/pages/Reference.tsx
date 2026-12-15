import { Link } from 'react-router-dom';
import { useReference } from '@/api/queries';
import { Card, ErrorCard, LoadingBlock, PageHeader, Pill } from '@/components/ui';
import { fmtDate } from '@/lib/format';

export default function Reference() {
  const ref = useReference();
  if (ref.isLoading) return <LoadingBlock label="Loading reference data" />;
  if (ref.isError) return <ErrorCard message={ref.error.message} onRetry={() => void ref.refetch()} />;
  const d = ref.data;
  if (!d) return null;
  return (
    <div>
      <PageHeader title="Reference data" subtitle="The bank’s stored policy, system rules and profile used for every check. Read-only here." />
      <div className="grid gap-4 md:grid-cols-2">
        {d.items.map((it) => (
          <Card key={it.kind} className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h2 className="text-lg font-semibold">{it.name}</h2>
              {it.available ? <Pill tone="success">In use</Pill> : <Pill tone="neutral" dashed tip={it.unavailable_reason ?? undefined}>Not in use</Pill>}
            </div>
            <p className="mt-1 text-sm text-ink-500">{it.detail}</p>
            <dl className="mt-3 grid grid-cols-[110px_1fr] gap-y-1 text-sm">
              <dt className="text-ink-500">Version</dt>
              <dd className="font-mono text-ink-700">{it.version ?? '—'}</dd>
              <dt className="text-ink-500">Date</dt>
              <dd className="text-ink-700">{it.date ? (/^\d{4}-\d{2}-\d{2}/.test(it.date) ? fmtDate(it.date) : it.date) : '—'}</dd>
            </dl>
            {!it.available && it.unavailable_reason && <p className="mt-3 rounded-lg bg-subtle px-3 py-2 text-sm text-ink-700">{it.unavailable_reason}</p>}
            <div className="mt-4">
              <div className="text-sm font-medium text-ink-900">Used by</div>
              {it.used_by.length ? (
                <ul className="mt-1 space-y-1 text-sm">
                  {it.used_by.slice(0, 6).map((r) => (
                    <li key={r.run_id}>
                      <Link to={`/runs/${r.run_id}`} className="text-accent hover:underline">{r.display_name}</Link>
                      <span className="text-ink-500"> · {fmtDate(r.created_at)}</span>
                    </li>
                  ))}
                  {it.used_by.length > 6 && <li className="text-ink-500">and {it.used_by.length - 6} more</li>}
                </ul>
              ) : (
                <p className="mt-1 text-sm text-ink-500">No checks have used this version yet.</p>
              )}
            </div>
          </Card>
        ))}
      </div>
      {d.rules.length > 0 && (
        <Card className="mt-6 overflow-x-auto">
          <h2 className="px-5 pt-5 text-lg font-semibold">System rules</h2>
          <table className="mt-3 w-full min-w-[640px] text-left text-sm">
            <thead className="bg-subtle text-ink-500">
              <tr>
                <th className="px-5 py-2.5 font-medium">Rule</th>
                <th className="px-5 py-2.5 font-medium">What it covers</th>
                <th className="px-5 py-2.5 font-medium">Version</th>
                <th className="px-5 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 font-medium">Last changed</th>
              </tr>
            </thead>
            <tbody>
              {d.rules.map((r) => (
                <tr key={r.rule_id} className="border-t border-line">
                  <td className="px-5 py-3 font-mono text-ink-900">{r.rule_id}</td>
                  <td className="px-5 py-3 text-ink-700">{r.subject}</td>
                  <td className="px-5 py-3 text-ink-700">{r.version}</td>
                  <td className="px-5 py-3"><Pill tone={r.status === 'live' ? 'success' : 'neutral'}>{r.status === 'live' ? 'Live' : r.status}</Pill></td>
                  <td className="px-5 py-3 text-ink-700">{fmtDate(r.last_changed)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
