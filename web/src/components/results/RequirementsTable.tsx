import { useVirtualizer } from '@tanstack/react-virtual';
import clsx from 'clsx';
import { ArrowDown, ArrowUp, Search } from 'lucide-react';
import { useMemo, useRef, useState } from 'react';
import type { RequirementRow } from '@/api/types';
import { EmptyState } from '@/components/ui';
import { NumbersPill, ReqStatus, SourcePill } from './statusPills';

type SortKey = 'status' | 'page' | 'title';
const STATUS_ORDER = { needs_review: 0, set_aside: 1, confirmed: 2 } as const;
const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'needs_review', label: 'Needs your review' },
  { key: 'confirmed', label: 'Confirmed' },
  { key: 'set_aside', label: 'Set aside' },
  { key: 'scanned', label: 'From scanned pages' },
] as const;
type FilterKey = (typeof FILTERS)[number]['key'];

const COLS = 'grid grid-cols-[minmax(0,1fr)_170px_64px_190px_110px] items-center gap-3';

export function RequirementsTable({ rows, onOpen }: { rows: RequirementRow[]; onOpen: (id: string) => void }) {
  const [filter, setFilter] = useState<FilterKey>('all');
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'status', dir: 1 });
  const parent = useRef<HTMLDivElement>(null);

  const counts = useMemo(() => {
    const c: Record<FilterKey, number> = { all: rows.length, needs_review: 0, confirmed: 0, set_aside: 0, scanned: 0 };
    for (const r of rows) {
      c[r.status] += 1;
      if (r.source === 'scanned') c.scanned += 1;
    }
    return c;
  }, [rows]);

  const shown = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const out = rows.filter((r) => {
      if (filter === 'scanned' ? r.source !== 'scanned' : filter !== 'all' && r.status !== filter) return false;
      if (!ql) return true;
      return `${r.title} ${r.quote} ${r.clause ?? ''} ${r.id}`.toLowerCase().includes(ql);
    });
    out.sort((a, b) => {
      let v = 0;
      if (sort.key === 'status') v = STATUS_ORDER[a.status] - STATUS_ORDER[b.status];
      else if (sort.key === 'page') v = (a.page ?? 9999) - (b.page ?? 9999);
      else v = a.title.localeCompare(b.title);
      return v * sort.dir || a.id.localeCompare(b.id);
    });
    return out;
  }, [rows, filter, q, sort]);

  const virt = useVirtualizer({ count: shown.length, getScrollElement: () => parent.current, estimateSize: () => 76, overscan: 8 });

  const header = (key: SortKey | null, label: string) =>
    key ? (
      <button
        type="button"
        onClick={() => setSort((s) => ({ key, dir: s.key === key ? (-s.dir as 1 | -1) : 1 }))}
        className="inline-flex items-center gap-1 font-medium hover:text-ink-900"
        aria-label={`Sort by ${label}`}
      >
        {label}
        {sort.key === key && (sort.dir === 1 ? <ArrowUp className="h-3.5 w-3.5" aria-hidden /> : <ArrowDown className="h-3.5 w-3.5" aria-hidden />)}
      </button>
    ) : (
      <span className="font-medium">{label}</span>
    );

  return (
    <div className="card overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter requirements">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              aria-pressed={filter === f.key}
              onClick={() => setFilter(f.key)}
              className={clsx('rounded-full border px-3 py-1 text-sm', filter === f.key ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line text-ink-700 hover:bg-subtle')}
            >
              {f.label} <span className="num text-ink-500">{counts[f.key]}</span>
            </button>
          ))}
        </div>
        <div className="relative ml-auto w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" aria-hidden />
          <label htmlFor="req-search" className="sr-only">Search requirements</label>
          <input id="req-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search requirements" className="h-9 w-full rounded-lg border border-line pl-9 pr-3 text-sm" />
        </div>
      </div>
      <div className="overflow-x-auto">
        <div className="min-w-[760px]" role="table" aria-label="Requirements" aria-rowcount={shown.length + 1}>
          <div role="rowgroup">
            <div className={clsx(COLS, 'bg-subtle px-4 py-2.5 text-sm text-ink-500')} role="row">
              <div role="columnheader">{header('title', 'Requirement')}</div>
              <div role="columnheader">{header('status', 'Status')}</div>
              <div role="columnheader">{header('page', 'Page')}</div>
              <div role="columnheader">{header(null, 'Numbers checked')}</div>
              <div role="columnheader">{header(null, 'Source')}</div>
            </div>
          </div>
          {shown.length === 0 ? (
            <div className="p-6" role="rowgroup">
              <div role="row"><div role="cell">
              <EmptyState title={rows.length ? 'No requirements match this filter.' : 'No requirements were found in this circular.'} />
              </div></div>
            </div>
          ) : (
            <div ref={parent} className="max-h-[560px] overflow-y-auto" role="rowgroup">
              <div role="presentation" style={{ height: virt.getTotalSize(), position: 'relative' }}>
                {virt.getVirtualItems().map((v) => {
                  const r = shown[v.index] as RequirementRow;
                  return (
                    <div
                      key={r.id}
                      role="row"
                      aria-rowindex={v.index + 2}
                      tabIndex={0}
                      onClick={() => onOpen(r.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          onOpen(r.id);
                        }
                      }}
                      className={clsx(COLS, 'absolute inset-x-0 cursor-pointer border-b border-line px-4 py-3 hover:bg-accent-soft focus-visible:bg-accent-soft')}
                      style={{ transform: `translateY(${v.start}px)`, height: v.size }}
                    >
                      <div className="min-w-0" role="cell">
                        <div className="truncate font-medium text-ink-900" title={r.title}>{r.title}</div>
                        <div className="truncate text-sm text-ink-500" title={r.quote}>{r.clause ? `${r.clause} · ` : ''}“{r.quote}”</div>
                      </div>
                      <div role="cell"><ReqStatus r={r} /></div>
                      <div role="cell" className="num text-ink-700">{r.page ?? '—'}</div>
                      <div role="cell"><NumbersPill r={r} /></div>
                      <div role="cell"><SourcePill source={r.source} doubleCheck={r.scanned_double_check} /></div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
