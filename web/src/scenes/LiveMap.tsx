import { useReducedMotion } from 'framer-motion';
import { useMemo } from 'react';
import type { AgentRecord } from '@/lib/agentRegistry';
import { liveBranches } from '@/lib/liveBranches';
import type { LiveState } from '@/lib/runState';
import { PALETTE } from '@/theme/palette';
import { Branches } from '@/ui/Branches';

/** The run as branches, top to bottom, beside the step being looked at. */
export function LiveMap({
  agents,
  state,
  fileName,
  selectedSlot,
  onSelectSlot,
}: {
  agents: AgentRecord[];
  state?: LiveState;
  fileName?: string;
  selectedSlot?: string | null;
  onSelectSlot: (slot: string) => void;
}) {
  const still = useReducedMotion();
  const { nodes, edges } = useMemo(() => liveBranches(agents, state), [agents, state]);
  const status = useMemo(() => new Map(agents.map((a) => [a.slot, a.status])), [agents]);
  const quiet = !agents.some((a) => a.eventCount > 0 || a.status !== 'pending');

  return (
    <div data-live-map="true" className="flex h-full min-h-0 flex-col rounded-card border border-foam bg-white p-4">
      <div className="mb-4 flex items-center justify-between gap-2">
        <span className="label">Live map</span>
        {fileName && <span className="max-w-[180px] truncate text-xs text-ink-2" title={fileName}>{fileName}</span>}
      </div>
      {quiet && (
        <p role="status" data-live-quiet="true" className="mb-3 rounded-chip border border-dashed border-foam px-3 py-2 text-xs text-ink-2">
          Backend is quiet. Nothing has been reported yet.
        </p>
      )}
      <div tabIndex={0} role="group" aria-label="Live steps" className="scroll-panel -m-1 min-h-0 flex-1 p-1">
        <Branches
          label="The steps of this check"
          size="compact"
          direction="down"
          nodes={nodes}
          edges={edges}
          picked={selectedSlot}
          onPick={onSelectSlot}
          canPick={(id) => !['pending', 'skipped'].includes(status.get(id) ?? 'pending')}
          extras={(e, path) => {
            if (status.get(e.to) === 'failed') return <g data-escalation-packet={e.to} />;
            // Work is passing along this line now.
            if (status.get(e.to) !== 'running' || status.get(e.from) !== 'completed') return null;
            return (
              <circle data-edge-packet={e.to} r={3} fill={PALETTE.pine} opacity={still ? 0 : 1}>
                {!still && <animateMotion dur="1.4s" repeatCount="indefinite" path={path} />}
              </circle>
            );
          }}
        />
      </div>
    </div>
  );
}
