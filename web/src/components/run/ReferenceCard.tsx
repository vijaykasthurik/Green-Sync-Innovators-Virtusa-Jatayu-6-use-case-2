import { CircleSlash, FileText, ListChecks, Scale, UserSquare } from 'lucide-react';
import { useReference } from '@/api/queries';
import { Card, ErrorCard, Pill, Skeleton } from '@/components/ui';
import { fmtDate } from '@/lib/format';

const ICON = { policy: FileText, rules: ListChecks, profile: UserSquare, active_requirements: Scale };

export function ReferenceCard() {
  const ref = useReference();
  return (
    <Card className="p-5">
      <h2 className="text-lg font-semibold">Compared against</h2>
      <p className="mt-1 text-sm text-ink-500">Your bank’s stored reference data. It is not changed by a check.</p>
      <div className="mt-4 space-y-3">
        {ref.isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}
        {ref.isError && <ErrorCard message="The reference data could not be loaded." onRetry={() => void ref.refetch()} />}
        {ref.data?.items.map((it) => {
          const Icon = it.available ? ICON[it.kind] : CircleSlash;
          return (
            <div key={it.kind} className="flex items-start gap-3 rounded-lg border border-line p-3">
              <Icon className={it.available ? 'mt-0.5 h-5 w-5 text-accent' : 'mt-0.5 h-5 w-5 text-ink-500'} aria-hidden />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-ink-900">{it.name}</span>
                  {!it.available && (
                    <Pill tone="neutral" dashed tip={it.unavailable_reason ?? undefined}>
                      Not included
                    </Pill>
                  )}
                </div>
                <div className="text-sm text-ink-500">
                  {it.detail}
                  {it.date ? ` · ${it.date.length <= 11 && /\d{4}-/.test(it.date) ? fmtDate(it.date) : it.date}` : ''}
                </div>
                {!it.available && it.unavailable_reason && (
                  <div className="mt-1 text-sm text-ink-700">{it.unavailable_reason}</div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
