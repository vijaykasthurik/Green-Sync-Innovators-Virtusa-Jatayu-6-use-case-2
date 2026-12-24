import * as RTooltip from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import { MemoryRouter } from 'react-router-dom';
import AdminPage from '@/scenes/AdminPage';
import DemoDashboard from '@/scenes/DemoDashboard';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <MotionConfig reducedMotion="always">
          <RTooltip.Provider>{ui}</RTooltip.Provider>
        </MotionConfig>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function mockJsonResponse(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  };
}

describe('DemoDashboard & AdminPage (C6)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('DemoDashboard renders honest not-available reasons and StageTrack', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        mockJsonResponse({
          pending_updates: { value: [], reason: null },
          rollout: { value: null, reason: 'not available — src/rollout/ is not yet merged onto main' },
          open_issues: { value: null, reason: 'not available — src/issues/ is not yet merged onto main' },
          gate2: { value: null, reason: 'not available — src/gate2/ is not yet merged onto main' },
          monitors: { value: null, reason: 'not available — src/rollout/ is not yet merged onto main' },
        }),
      ),
    );

    wrap(<DemoDashboard />);
    await waitFor(() => {
      expect(screen.getAllByText(/not yet merged onto main/i).length).toBeGreaterThanOrEqual(2);
    });
    const track = screen.getByRole('group', { name: /Rollout stage track/i });
    expect(track).toHaveAttribute('data-stage-unknown', 'true');
    expect(track.querySelector('[data-stage-indicator="true"]')).toBeNull();
    expect(track.querySelector('[aria-current="step"]')).toBeNull();
    expect(screen.getByText(/stage not known/i)).toBeInTheDocument();
  });

  it('AdminPage shows stage not known instead of defaulting to 5% when rollout is unavailable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        mockJsonResponse({
          pending_updates: { value: [], reason: null },
          rollout: { value: null, reason: 'not available' },
          open_issues: { value: [], reason: null },
          gate2: { value: null, reason: 'not available' },
          monitors: { value: null, reason: 'not available' },
        }),
      ),
    );

    wrap(<AdminPage />);
    await waitFor(() => {
      expect(screen.getByText(/stage not known/i)).toBeInTheDocument();
    });
    const track = screen.getByRole('group', { name: /Rollout stage track/i });
    expect(track).toHaveAttribute('data-stage-unknown', 'true');
    expect(track.querySelector('[data-stage-indicator="true"]')).toBeNull();
    expect(track.querySelector('[aria-current="step"]')).toBeNull();
  });

  it('AdminPage arms Roll back on critical issue and refuses single click', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      mockJsonResponse({
        pending_updates: {
          value: [
            {
              update_id: 'RBU-0031',
              entry_id: 'RBE-8',
              rule_id: 'RULE-MSE-COLLATERAL-01',
              from_revision: 7,
              to_revision: 8,
              diff: 'threshold 20L -> 25L',
              detected_at: '2026-12-23T00:00:00Z',
              decision: 'pending',
            },
          ],
          reason: null,
        },
        rollout: {
          value: { rule_id: 'RULE-MSE-COLLATERAL-01', version: 4, stage: 25 },
          reason: null,
        },
        open_issues: {
          value: [
            {
              issue_id: 'ISS-0007',
              user_id: 'user-3',
              severity: 'critical',
              description: 'Collateral demanded below 25L',
              status: 'open',
            },
          ],
          reason: null,
        },
        gate2: { value: null, reason: 'not available' },
        monitors: { value: { status: 'green' }, reason: null },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    wrap(<AdminPage />);
    await waitFor(() => {
      expect(screen.getByText('Rollback Armed')).toBeInTheDocument();
    });
    // Reason input starts empty rather than pre-filled with a fabricated audit reason
    expect(screen.getByLabelText('Decision reason')).toHaveValue('');
    // Real IssueQueue component is mounted with data-issue-queue and data-rollback-armed
    const queue = document.querySelector('[data-issue-queue="true"]');
    expect(queue).not.toBeNull();
    expect(queue).toHaveAttribute('data-rollback-armed', 'true');
    expect(screen.getByText('RBU-0031')).toBeInTheDocument();
    expect(screen.getByText('ISS-0007')).toBeInTheDocument();

    // Single click on Reject or Roll back MUST NOT trigger mutation
    const callsBefore = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByRole('button', { name: /Reject/i }));
    const rbBtn = screen.getAllByRole('button', { name: /Roll back/i })[0];
    if (rbBtn) fireEvent.click(rbBtn);
    expect(fetchMock.mock.calls.length).toBe(callsBefore);
  });

  it('AdminPage sends acknowledge and hold (not acknowledged/held) with typed reason', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      mockJsonResponse({
        pending_updates: { value: [], reason: null },
        rollout: { value: { rule_id: 'RULE-MSE-COLLATERAL-01', version: 4, stage: 25 }, reason: null },
        open_issues: {
          value: [
            {
              issue_id: 'ISS-0007',
              user_id: 'user-3',
              severity: 'critical',
              description: 'Collateral demanded below 25L',
              status: 'open',
            },
          ],
          reason: null,
        },
        gate2: { value: null, reason: 'not available' },
        monitors: { value: { status: 'green' }, reason: null },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    wrap(<AdminPage />);
    await waitFor(() => {
      expect(screen.getByText('ISS-0007')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Action reason for ISS-0007'), {
      target: { value: 'Verified by compliance lead' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    await waitFor(() => {
      const ackCall = fetchMock.mock.calls.find(([url]) => String(url).includes('/api/issues/ISS-0007/action'));
      expect(ackCall).toBeDefined();
      expect(JSON.parse(ackCall?.[1]?.body as string)).toEqual({
        action: 'acknowledge',
        reason: 'Verified by compliance lead',
      });
    });

    fireEvent.change(screen.getByLabelText('Action reason for ISS-0007'), {
      target: { value: 'Holding pending review' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Hold' }));
    await waitFor(() => {
      const actionCalls = fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/issues/ISS-0007/action'));
      expect(actionCalls.length).toBeGreaterThanOrEqual(2);
      expect(JSON.parse(actionCalls[1]?.[1]?.body as string)).toEqual({
        action: 'hold',
        reason: 'Holding pending review',
      });
    });
  });
});
