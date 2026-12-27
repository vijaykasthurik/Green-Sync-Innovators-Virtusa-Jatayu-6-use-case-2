import { useQuery } from '@tanstack/react-query';
import { api, isApiError } from '@/api/client';
import { Chip } from '@/ui/kit';

export interface Account {
  id: string;
  name: string;
  email: string;
  role: string;
  active: boolean;
}

/** Every account that can sign in. `cohort` is what the rollout says about staff accounts. */
export function AccountsPanel({ cohort }: { cohort: string }) {
  const q = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => api<{ users: Account[] }>('/api/admin/users'),
  });
  const users = q.data?.users;

  return (
    <section aria-label="Accounts" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
      <div className="mb-4 flex items-baseline gap-3">
        <h2 className="font-display text-lg font-medium text-[#1F2E4A]">Accounts</h2>
        {users && <span className="text-xs text-[#6C747C]">{users.length} accounts</span>}
      </div>
      {q.isLoading && <p className="text-sm text-[#6C747C]">Loading accounts…</p>}
      {q.isError && (
        <p role="alert" className="text-sm text-[#A32D2D]">
          The accounts could not be read: {isApiError(q.error) ? q.error.message : String(q.error)}
        </p>
      )}
      {users?.length === 0 && <p className="text-sm text-[#6C747C]">The account store holds no accounts.</p>}
      {users && users.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-[#889098]/40 text-[11px] uppercase tracking-[0.05em] text-[#6C747C]">
              <tr>
                {['Name', 'Email', 'Role', 'Active', 'Rollout cohort'].map((h) => (
                  <th key={h} className="py-2.5 pr-4 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-t border-[#889098]/25 text-[#343A40]">
                  <td className="py-3 pr-4 font-medium text-[#1F2E4A]">{u.name}</td>
                  <td className="py-3 pr-4">{u.email}</td>
                  <td className="py-3 pr-4">{u.role}</td>
                  <td className="py-3 pr-4">
                    <Chip s={u.active ? 'ok' : 'idle'}>{u.active ? 'active' : 'cannot sign in'}</Chip>
                  </td>
                  <td className="py-3 pr-4 text-[#6C747C]">{cohort}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
