// The run as the six agents and the checks between them. A1 and A2 are two paths that do not touch
// until C3, because neither reader sees the other's answer.
import clsx from 'clsx';
import { agentMap, type MapId, type MapNode } from '@/lib/agentMap';
import type { LiveState } from '@/lib/runState';
import type { UiEvent } from '@/api/types';

const WORD: Record<MapNode['state'], string> = {
  waiting: 'Waiting',
  working: 'Working',
  done: 'Done',
  blocked: 'Blocked',
  'not-run': 'Did not run',
};

function Node({ node, picked, onPick }: { node: MapNode; picked: boolean; onPick: (id: MapId) => void }) {
  const { state, hue } = node;
  return (
    <button
      type="button"
      data-map-node={node.id}
      data-state={state}
      aria-pressed={picked}
      aria-label={`${node.code} ${node.name}: ${WORD[state]}${node.text ? `. ${node.text}` : ''}`.trim()}
      onClick={() => onPick(node.id)}
      className={clsx(
        'w-full min-w-0 rounded-lg border-2 px-3 py-2 text-left',
        state === 'waiting' && 'border-[#889098] bg-white',
        state === 'not-run' && 'border-dashed border-[#889098] bg-[#F8F9FA]',
        state === 'working' && 'bg-white motion-safe:animate-pulse',
        state === 'blocked' && 'border-[#A32D2D] bg-white',
        picked && 'ring-2 ring-offset-2 ring-[#343A40]',
      )}
      style={
        state === 'working' ? { borderColor: hue } : state === 'done' ? { borderColor: hue, backgroundColor: `${hue}14` } : undefined
      }
    >
      <span className="flex items-baseline justify-between gap-2">
        <span className="truncate text-[13px] font-medium" style={{ color: state === 'waiting' || state === 'not-run' ? '#343A40' : hue }}>
          {node.code && <span className="mono mr-1.5">{node.code}</span>}
          {node.name}
        </span>
        <span className={clsx('shrink-0 text-[11px]', state === 'blocked' ? 'text-[#A32D2D]' : 'text-[#6C747C]')}>{WORD[state]}</span>
      </span>
      {node.text && (
        <span className={clsx('mt-1 block break-words text-[11px] leading-4', state === 'blocked' ? 'text-[#A32D2D]' : 'text-[#343A40]')}>
          {node.text}
        </span>
      )}
    </button>
  );
}

const Down = () => <span aria-hidden className="mx-auto block h-3 w-px bg-[#889098]" />;

export function LiveMap({
  state,
  events,
  picked,
  onPick,
}: {
  state: LiveState;
  events: UiEvent[];
  picked: MapId | null;
  onPick: (id: MapId) => void;
}) {
  const map = agentMap(state, events);
  const at = (id: MapId) => <Node node={map[id]} picked={picked === id} onPick={onPick} />;
  return (
    <div data-live-map="true" role="group" aria-label="The steps of this check" className="rounded-card border border-line bg-white p-4">
      {events.length === 0 && (
        <p role="status" data-live-quiet="true" className="mb-3 text-xs text-[#6C747C]">
          Backend is quiet. Nothing has been reported yet.
        </p>
      )}
      {at('ingest')}
      <span aria-hidden className="mx-auto block h-3 w-1/2 border-x border-t border-[#889098]" />
      <div className="grid grid-cols-2 gap-6">
        <div data-lane="a1" className="min-w-0">
          {at('a1')}
          <Down />
          {at('c1a')}
        </div>
        <div data-lane="a2" className="min-w-0">
          {at('a2')}
          <Down />
          {at('c1b')}
        </div>
      </div>
      <span aria-hidden className="mx-auto block h-3 w-1/2 border-x border-b border-[#889098]" />
      {at('c3')}
      <Down />
      <div className="grid grid-cols-2 gap-6">
        {at('a3')}
        {at('a4')}
      </div>
      <Down />
      {at('a5')}
      {(['c2', 'c4', 'c5', 'a6', 'c6'] as const).map((id) => (
        <div key={id}>
          <Down />
          {at(id)}
        </div>
      ))}
    </div>
  );
}
