// The run's log, under the map: every event as it arrives, newest at the bottom.
import clsx from 'clsx';
import { useLayoutEffect, useRef } from 'react';
import type { StreamNote } from '@/api/useRunEvents';
import type { UiEvent } from '@/api/types';

/** One line, built only from what the event carries. */
export function logLine(e: UiEvent): string {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  const extra: string[] = [];
  if (typeof d.confidence === 'number') extra.push(`confidence ${d.confidence.toFixed(2)}`);
  return [e.message, ...extra].join(' · ');
}

const clock = (ts: string) => {
  const t = new Date(ts);
  return Number.isNaN(t.getTime()) ? ts : t.toLocaleTimeString('en-GB', { hour12: false });
};

export function LiveLog({ events, notes, running }: { events: UiEvent[]; notes: StreamNote[]; running: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);

  // Follow the newest line inside this box only, and leave a reader who has scrolled up alone.
  useLayoutEffect(() => {
    const el = box.current;
    if (el && atBottom.current) el.scrollTop = el.scrollHeight;
  }, [events.length, notes.length]);

  const rows = [
    ...events.map((e) => ({ key: `e${e.seq}`, order: e.seq, ts: e.ts, text: logLine(e), bad: e.status === 'failed', warn: e.status === 'warning' })),
    ...notes.map((n, i) => ({ key: `n${i}`, order: n.afterSeq + 0.5, ts: n.at, text: n.text, bad: false, warn: true })),
  ].sort((a, b) => a.order - b.order);

  return (
    <section aria-label="Run log" className="rounded-card border border-line bg-white">
      <div className="flex items-center justify-between border-b border-hair px-4 py-2">
        <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6C747C]">Log</span>
        <span className="mono text-[11px] text-[#6C747C]">{events.length} events</span>
      </div>
      <div
        ref={box}
        data-live-log="true"
        role="log"
        aria-live="polite"
        aria-label="Run log lines"
        tabIndex={0}
        onScroll={(ev) => {
          const el = ev.currentTarget;
          atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        }}
        className="mono h-44 overflow-y-auto px-4 py-2 text-xs leading-5"
      >
        {rows.length === 0 && (
          <p className="text-[#6C747C]">{running ? 'Nothing has been reported yet.' : 'No events were recorded.'}</p>
        )}
        {rows.map((r) => (
          <div key={r.key} className={clsx('flex gap-3 motion-safe:animate-[fadeIn_200ms_ease-out]', r.bad ? 'text-[#A32D2D]' : r.warn ? 'text-[#8A5A05]' : 'text-ink')}>
            <span className="shrink-0 text-[#6C747C]">{clock(r.ts)}</span>
            <span className="min-w-0 break-words">{r.text}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
