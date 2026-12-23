import { render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import type { AgentRecord } from '@/lib/agentRegistry';
import { LiveMap } from '@/scenes/LiveMap';

function makeAgent(partial: Partial<AgentRecord>): AgentRecord {
  return {
    slot: 'a1',
    role: 'Extractor',
    status: 'pending',
    startedAt: null,
    endedAt: null,
    lastEvent: null,
    eventCount: 0,
    description: '',
    progress: null,
    ...partial,
  };
}

describe('LiveMap (C3)', () => {
  it('shows quiet backend state with no packets when idle', () => {
    const { container } = render(
      <MotionConfig reducedMotion="user">
        <LiveMap
          agents={[makeAgent({ slot: 'ingest', role: 'Source · Document' }), makeAgent({ slot: 'a1', role: 'Extractor' })]}
          onSelectSlot={() => {}}
        />
      </MotionConfig>,
    );
    expect(screen.getByText(/Backend is quiet/i)).toBeInTheDocument();
    expect(container.querySelector('[data-edge-packet]')).toBeNull();
  });

  it('caps breathing glow at 2 nodes and routes failed gates to escalation', () => {
    const { container } = render(
      <MotionConfig reducedMotion="user">
        <LiveMap
          agents={[
            makeAgent({ slot: 'ingest', role: 'Source · Document', status: 'completed', eventCount: 2 }),
            makeAgent({ slot: 'a1', role: 'Extractor', status: 'running', eventCount: 1 }),
            makeAgent({ slot: 'a2', role: 'Verifier', status: 'running', eventCount: 1 }),
            makeAgent({ slot: 'a3', role: 'Advocate', status: 'running', eventCount: 1 }),
            makeAgent({ slot: 'C3', role: 'Grounding · Comparator', status: 'failed', eventCount: 1 }),
          ]}
          onSelectSlot={() => {}}
        />
      </MotionConfig>,
    );
    expect(container.querySelectorAll('.breathe').length).toBeLessThanOrEqual(2);
    expect(container.querySelector('[data-edge-packet="a1"]')).not.toBeNull();
    expect(container.querySelector('[data-escalation-packet="C3"]')).not.toBeNull();
    expect(screen.getByText(/routed to escalation/i)).toBeInTheDocument();
  });
});
