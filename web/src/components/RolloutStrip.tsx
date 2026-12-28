import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { Btn, Chip, Label, Mono, Tip } from '@/ui/kit';

export type MonitorHealth = 'green' | 'unknown' | 'red';

export interface RolloutStripState {
  ruleId: string;
  version: number;
  stage: number;
  userCount: number;
  monitorName?: string;
  monitorState: MonitorHealth;
  rolledBackToVersion?: number | null;
}

const STAGES = [5, 25, 50, 100] as const;

const MONITOR_DOT_CLASS: Record<MonitorHealth, string> = {
  green: 'bg-ok',
  // A ring, not a disc: unknown is told apart by shape as well as shade.
  unknown: 'border-2 border-yellow',
  red: 'bg-bad',
};

const MONITOR_LABEL: Record<MonitorHealth, string> = {
  green: 'green',
  unknown: 'unknown',
  red: 'red',
};

export interface RolloutStripProps {
  /** Initial snapshot before SSE events arrive. Null hides the strip until real data arrives. */
  initialState: RolloutStripState | null;
  /** Override SSE endpoint URL (defaults to /api/admin/events). */
  eventUrl?: string;
  /** Disable SSE connection (useful in isolated tests). */
  disableStream?: boolean;
  /** Called when an SSE event updates the strip state. */
  onEvent?: (next: RolloutStripState) => void;
}

export function RolloutStrip({
  initialState,
  eventUrl = '/api/admin/events',
  disableStream = false,
  onEvent,
}: RolloutStripProps) {
  const [state, setState] = useState<RolloutStripState | null>(initialState);
  const [dismissedRollbackVersion, setDismissedRollbackVersion] = useState<number | null>(null);

  useEffect(() => {
    setState(initialState);
  }, [initialState]);

  useEffect(() => {
    if (disableStream || typeof EventSource === 'undefined') return;
    const es = new EventSource(eventUrl, { withCredentials: true });
    const handleMessage = (ev: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(ev.data) as Partial<RolloutStripState>;
        setState((prev) => {
          if (!prev) {
            if (
              typeof parsed.ruleId !== 'string' ||
              typeof parsed.version !== 'number' ||
              typeof parsed.stage !== 'number' ||
              typeof parsed.userCount !== 'number'
            ) {
              return prev;
            }
            const next: RolloutStripState = {
              ruleId: parsed.ruleId,
              version: parsed.version,
              stage: parsed.stage,
              userCount: parsed.userCount,
              monitorName: parsed.monitorName,
              monitorState:
                parsed.monitorState === 'green' ||
                parsed.monitorState === 'red' ||
                parsed.monitorState === 'unknown'
                  ? parsed.monitorState
                  : 'unknown',
              rolledBackToVersion: parsed.rolledBackToVersion ?? null,
            };
            onEvent?.(next);
            return next;
          }
          const next: RolloutStripState = {
            ...prev,
            ...parsed,
            monitorState:
              parsed.monitorState === 'green' ||
              parsed.monitorState === 'red' ||
              parsed.monitorState === 'unknown'
                ? parsed.monitorState
                : prev.monitorState,
          };
          onEvent?.(next);
          return next;
        });
        if (parsed.rolledBackToVersion != null) {
          setDismissedRollbackVersion(null);
        }
      } catch {
        /* ignore malformed event */
      }
    };
    es.addEventListener('admin', handleMessage as EventListener);
    return () => {
      es.close();
    };
  }, [eventUrl, disableStream, onEvent]);

  if (!state) return null;

  const monitorName = state.monitorName ?? 'Rollout monitor';
  const monitorText = `${monitorName}: ${MONITOR_LABEL[state.monitorState]}`;
  const showRollbackBanner =
    state.rolledBackToVersion != null && state.rolledBackToVersion !== dismissedRollbackVersion;

  return (
    <aside
      aria-label="Rollout status strip"
      data-rollout-strip="true"
      className="on-dark border-b border-foam bg-ink-900 px-4 py-2 text-ivory-light"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <Label className="!text-foam">Rollout</Label>
          <Mono className="text-xs font-medium text-ivory-light">{state.ruleId}</Mono>
          <Chip s="idle" mono className="!border-ink-600 !bg-ink-800 !text-ivory-light">
            v{state.version}
          </Chip>

          {/* Read-only 4-dot stage track (never interactive) */}
          <div
            role="img"
            aria-label={`Read-only rollout stage ${state.stage} percent`}
            data-readonly-track="true"
            className="flex items-center gap-2 rounded-pill border border-ink-600 bg-ink-800 px-3 py-1"
          >
            {STAGES.map((stageVal) => {
              const isCurrent = state.stage === stageVal;
              const isPassed = state.stage > stageVal;
              return (
                <span key={stageVal} className="inline-flex items-center gap-1">
                  <span
                    data-stage-dot={stageVal}
                    data-active={isCurrent ? 'true' : 'false'}
                    className={
                      isCurrent
                        ? 'h-2.5 w-2.5 rounded-pill bg-yellow'
                        : isPassed
                          ? 'h-2 w-2 rounded-pill bg-ivory-dark'
                          : 'h-2 w-2 rounded-pill border border-ink-500 bg-transparent'
                    }
                  />
                  <span
                    className={
                      isCurrent
                        ? 'mono text-xs font-medium text-yellow'
                        : 'mono text-xs text-foam'
                    }
                  >
                    {stageVal}%
                  </span>
                </span>
              );
            })}
          </div>

          <span className="mono text-xs text-foam">
            {state.userCount} {state.userCount === 1 ? 'user' : 'users'}
          </span>
        </div>

        <div className="flex items-center gap-3">
          <Tip content={<span>{monitorText}</span>}>
            <span
              tabIndex={0}
              aria-label={monitorText}
              data-monitor-state={state.monitorState}
              className="inline-flex items-center gap-2 rounded-pill border border-ink-600 bg-ink-800 px-2.5 py-1 text-xs text-ivory-light"
            >
              <span
                aria-hidden
                className={`h-2 w-2 rounded-pill ${MONITOR_DOT_CLASS[state.monitorState]}`}
              />
              <span>{monitorText}</span>
            </span>
          </Tip>
        </div>
      </div>

      {showRollbackBanner && (
        <div
          role="status"
          data-rollback-banner="true"
          className="mt-2 flex items-center justify-between gap-3 rounded-sm border border-action-fg bg-action-bg px-3 py-1.5 text-xs text-action-fg"
        >
          <span>
            Rolled back to <Mono>v{state.rolledBackToVersion}</Mono>.
          </span>
          <Btn
            kind="ghost"
            size="sm"
            aria-label="Dismiss rollback notice"
            onClick={() => setDismissedRollbackVersion(state.rolledBackToVersion ?? null)}
            className="!h-6 !px-1.5 !text-action-fg"
          >
            <X className="h-3.5 w-3.5" aria-hidden />
          </Btn>
        </div>
      )}
    </aside>
  );
}
