import { render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import type { AgentRecord } from '@/lib/agentRegistry';
import { LiveMap } from '@/scenes/LiveMap';
import { GapWorkbench, humanLocation } from '@/scenes/LiveWorkbench';
import { initialState } from '@/lib/runState';
import type { UiEvent } from '@/api/types';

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

describe('GapWorkbench & humanLocation', () => {
  it('handles non-string values safely in humanLocation', () => {
    expect(humanLocation({ clause: 'Clause 8' }, 2)).toEqual({ label: 'page 2', raw: null });
    expect(humanLocation('UPLOAD-abc::clause-3', 1)).toEqual({
      label: 'Clause 3 · page 1',
      raw: 'UPLOAD-abc::clause-3',
    });
  });

  it('renders coverage_checked object clauses without crashing', () => {
    const state = { ...initialState(), coverage: { flagged: 1, done: true } };
    const events: UiEvent[] = [
      {
        seq: 180,
        ts: '2026-12-24T15:40:00Z',
        stage: 'readers',
        kind: 'coverage_checked',
        status: 'progress',
        message: 'Coverage checked',
        role: 'reader',
        page: null,
        clause: null,
        detail: {
          clauses: [
            {
              clause: 'Clause 8',
              page: 2,
              quote: 'These Directions shall come into force with immediate effect.',
            },
          ],
        },
      },
    ];
    render(<GapWorkbench state={state} events={events} />);
    expect(screen.getByText(/Clause 8 · page 2/i)).toBeInTheDocument();
    expect(screen.getByText(/immediate effect/i)).toBeInTheDocument();
  });
});
