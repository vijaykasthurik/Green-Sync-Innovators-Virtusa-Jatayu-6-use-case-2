import { Chip, NOT_REPORTED } from '@/ui/kit';

export type MonitorStatus = 'green' | 'red' | 'unknown';

export interface Monitor {
  name: string;
  status: MonitorStatus;
  reason: string;
}

export interface MonitorsSummary {
  status: MonitorStatus;
  summary: string;
  monitors: Monitor[];
}

const TONE = { green: 'ok', red: 'bad', unknown: 'idle' } as const;

/** The overall state, exactly as the API reports it. "Unknown" is never given a colour. */
export function MonitorsChip({ monitors }: { monitors: MonitorsSummary | null }) {
  return (
    <Chip s={monitors ? TONE[monitors.status] : 'idle'} dashed={monitors?.status !== 'green' && monitors?.status !== 'red'}>
      Monitors: {monitors ? monitors.status : 'not running'}
    </Chip>
  );
}

/** Each monitor with its own reason. Without monitors, the API's reason why there are none. */
export function MonitorList({ monitors, reason }: { monitors: MonitorsSummary | null; reason: string | null | undefined }) {
  if (!monitors) return <p className="mt-3 text-xs italic text-ink-3">{reason ?? NOT_REPORTED}</p>;
  return (
    <ul aria-label="Rollout monitors" className="mt-3 grid gap-2 sm:grid-cols-2">
      {monitors.monitors.map((m) => (
        <li key={m.name} data-monitor={m.name} data-monitor-status={m.status} className="flex items-start gap-2 text-xs text-ink-2">
          <Chip s={TONE[m.status]} dashed={m.status === 'unknown'}>{m.status}</Chip>
          <span className="min-w-0 pt-0.5">
            <span className="font-medium text-black">{m.name}</span>: {m.reason}
          </span>
        </li>
      ))}
    </ul>
  );
}
