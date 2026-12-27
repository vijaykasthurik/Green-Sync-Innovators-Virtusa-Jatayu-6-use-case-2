// The pieces every role's first screen is made of: what needs this person now, then the rest.
import clsx from 'clsx';
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Failure, Loading, useWait } from './kit';

export function Page({ title, lead, action, children }: { title: string; lead?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[1200px] space-y-8 px-2 py-6 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#889098]/25 pb-5">
        <div className="min-w-0">
          <h1 className="font-display text-[28px] font-semibold tracking-[-0.025em] text-[#1F2E4A]">{title}</h1>
          {lead && <p className="mt-1.5 max-w-prose text-sm text-[#343A40]">{lead}</p>}
        </div>
        {action}
      </div>
      {children}
    </div>
  );
}

interface Query {
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => unknown;
}

/**
 * One list, and the four things it can be: still being read, unreadable, empty, or its rows.
 * `loading` names what is being read. The count is left out until it is known.
 */
export function Group<T>({
  title,
  note,
  items,
  query,
  loading,
  empty,
  first,
  children,
}: {
  title: string;
  note?: ReactNode;
  items: T[] | undefined;
  query: Query;
  loading: string;
  empty: string;
  /** Show only this many until the person asks for the rest. */
  first?: number;
  children: (item: T) => ReactNode;
}) {
  const wait = useWait(query.isLoading);
  const [all, setAll] = useState(false);
  const shown = first && !all ? items?.slice(0, first) : items;
  return (
    <section aria-label={title} className="space-y-3">
      <h2 className="font-sans text-lg font-medium text-ink">
        {title}
        {items && ` (${items.length})`}
      </h2>
      {note && <p className="max-w-prose text-sm text-ink-2">{note}</p>}
      {wait && <Loading wait={wait} label={loading} size="small" />}
      {!wait && query.isError && <Failure message={query.error?.message ?? 'This could not be read.'} onRetry={() => void query.refetch()} />}
      {!wait && !query.isError && !query.isLoading && !items && <p className="text-sm text-ink-2">Not reported.</p>}
      {!wait && items?.length === 0 && (
        <p className="rounded-[14px] border border-dashed border-[#889098]/50 bg-white/70 px-5 py-5 text-sm text-[#6C747C]">
          {empty}
        </p>
      )}
      {!wait && shown && shown.length > 0 && <ul className="space-y-3">{shown.map(children)}</ul>}
      {!wait && items && shown && shown.length < items.length && (
        <button type="button" onClick={() => setAll(true)} className="text-sm text-ink underline underline-offset-2">
          Show all {items.length}
        </button>
      )}
    </section>
  );
}

export function Card({ children, className, id }: { children: ReactNode; className?: string; id?: string }) {
  return (
    <li
      id={id}
      className={clsx(
        'rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_8px_20px_-12px_rgba(31,46,74,0.08)] transition-all duration-150 hover:border-[#889098]/60',
        className,
      )}
    >
      {children}
    </li>
  );
}

/** The one action of a card. `main` is for the thing this person is here to do. */
export function Go({ to, main, label, children }: { to: string; main?: boolean; label?: string; children: ReactNode }) {
  return (
    <Link
      to={to}
      aria-label={label}
      className={clsx(
        'inline-flex h-10 shrink-0 items-center rounded-sm px-4 text-sm font-medium transition-colors',
        main ? 'btn-primary-key' : 'border border-line bg-white text-ink hover:border-pine',
      )}
    >
      {children}
    </Link>
  );
}

/** A short run of facts, separated the same way everywhere. */
export function Facts({ items }: { items: (string | null | undefined | false)[] }) {
  return <p className="mt-1 text-sm text-ink-2">{items.filter(Boolean).join(', ')}</p>;
}
