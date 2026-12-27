import * as RTooltip from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import { MemoryRouter } from 'react-router-dom';
import { roleCan, type Action, type Role } from '@/auth/access';
import AdminPage from '@/scenes/AdminPage';
import DemoDashboard from '@/scenes/DemoDashboard';

const who = vi.hoisted(() => ({ role: 'admin' }));
vi.mock('@/auth/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'u-1', role: who.role }, can: (a: Action) => roleCan(who.role as Role, a) }),
}));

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

const STAGES = {
  value: [
    { stage: 5, users: 1 },
    { stage: 25, users: 2 },
    { stage: 50, users: 3 },
    { stage: 100, users: 5 },
  ],
  reason: null,
};
/** Sections every dashboard answer has. Each test overrides the ones it is about. */
const COMMON = {
  rulebook_source: { value: null, reason: 'No rulebook source is connected' },
  comparison: { value: null, reason: 'No finished check has a comparison to show' },
  stages: STAGES,
};

describe('DemoDashboard & AdminPage (C6)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('DemoDashboard renders honest not-available reasons and StageTrack', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        mockJsonResponse({
          ...COMMON,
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
          ...COMMON,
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
        ...COMMON,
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
              rule_id: 'RULE-MSE-COLLATERAL-01',
              rule_version: 4,
              stage: 25,
              reported_at: '2026-12-23T00:00:00Z',
              severity: 'critical',
              description: 'Collateral demanded below 25L',
              status: 'open',
            },
          ],
          reason: null,
        },
        gate2: { value: null, reason: 'not available' },
        monitors: { value: { status: 'green', summary: '', monitors: [] }, reason: null },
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
        ...COMMON,
        pending_updates: { value: [], reason: null },
        rollout: { value: { rule_id: 'RULE-MSE-COLLATERAL-01', version: 4, stage: 25 }, reason: null },
        open_issues: {
          value: [
            {
              issue_id: 'ISS-0007',
              user_id: 'user-3',
              rule_id: 'RULE-MSE-COLLATERAL-01',
              rule_version: 4,
              stage: 25,
              reported_at: '2026-12-23T00:00:00Z',
              severity: 'critical',
              description: 'Collateral demanded below 25L',
              status: 'open',
            },
          ],
          reason: null,
        },
        gate2: { value: null, reason: 'not available' },
        monitors: { value: { status: 'green', summary: '', monitors: [] }, reason: null },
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
    fireEvent.click(screen.getByRole('button', { name: 'Hold (keep open)' }));
    await waitFor(() => {
      const actionCalls = fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/issues/ISS-0007/action'));
      expect(actionCalls.length).toBeGreaterThanOrEqual(2);
      expect(JSON.parse(actionCalls[1]?.[1]?.body as string)).toEqual({
        action: 'hold',
        reason: 'Holding pending review',
      });
    });
  });

  const nothing = { value: null, reason: 'nothing in progress' };
  const answer = (changes: Record<string, unknown>) =>
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        mockJsonResponse({
          ...COMMON,
          pending_updates: { value: [], reason: null },
          rollout: nothing,
          open_issues: { value: [], reason: null },
          gate2: nothing,
          monitors: nothing,
          ...changes,
        }),
      ),
    );

  it('AdminPage lists every pending update, however many there are', async () => {
    const value = Array.from({ length: 7 }, (_, i) => ({
      update_id: `RBU-${i}`, entry_id: 'E', rule_id: 'R', from_revision: 1, to_revision: 2, diff: 'd', detected_at: '', decision: 'pending',
    }));
    answer({ pending_updates: { value, reason: null } });
    wrap(<AdminPage />);
    expect(await screen.findByText('7 pending')).toBeInTheDocument();
    for (const u of value) expect(screen.getByText(u.update_id)).toBeInTheDocument();
  });

  it('offers Fetch Rulebook only when a source is connected, and otherwise says it is not', async () => {
    answer({});
    const { unmount } = wrap(<AdminPage />);
    expect(await screen.findByText('No rulebook source is connected')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Fetch Rulebook/ })).toBeNull();
    unmount();
    answer({ rulebook_source: { value: { connected: true }, reason: null } });
    wrap(<AdminPage />);
    expect(await screen.findByRole('button', { name: /Fetch Rulebook/ })).toBeInTheDocument();
  });

  it.each([
    ['AdminPage', AdminPage],
    ['DemoDashboard', DemoDashboard],
  ])('%s shows each monitor with its own reason, and unknown as unknown', async (_name, Page) => {
    const monitors = [
      { name: 'decisions', status: 'green', reason: '12 decisions at this stage' },
      { name: 'error rate', status: 'red', reason: '3 of 50 decisions could not be made' },
      { name: 'disagreement', status: 'unknown', reason: 'only 4 comparisons at this stage; 20 are needed' },
    ];
    answer({ monitors: { value: { status: 'red', summary: 's', monitors }, reason: null } });
    wrap(<Page />);
    for (const m of monitors) expect(await screen.findByText(new RegExp(m.reason))).toBeInTheDocument();
    expect(document.querySelector('[data-monitor="disagreement"]')).toHaveAttribute('data-monitor-status', 'unknown');
  });

  it('the dashboard comparison shows the three sides, and says from the API which one is missing', async () => {
    const side = (value: string | null, reason: string | null = null) => ({ value, source: null, reason });
    const gone = 'Not checked — the policy was withdrawn';
    const missing = { status: 'not_compared_missing_policy', reason: gone, differences: null };
    const value = {
      run_id: 'r-1', run_name: 'circular.pdf', checked_at: null, finding_id: 'F-001', rule_id: 'R',
      circular: side('loans up to 20 lakh'), policy: side(null, gone), rule: side('IF amount > 500000'),
      pairs: {
        circular_policy: missing,
        policy_rule: missing,
        circular_rule: { status: 'compared', reason: null, differences: [{ field: 'effective_date', left: 'a', right: 'b' }] },
      },
    };
    answer({ comparison: { value, reason: null } });
    const { unmount } = wrap(<DemoDashboard />);
    expect(await screen.findByText('loans up to 20 lakh')).toBeInTheDocument();
    expect(screen.getByText('IF amount > 500000')).toBeInTheDocument();
    // The policy side, the gutter beside it, and the other gutter each give the reason.
    expect(screen.getAllByText(new RegExp(`${gone}$`)).length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText(/differs in effective date/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'circular.pdf' })).toHaveAttribute('href', '/runs/r-1?tab=comparisons');
    unmount();

    const pair = (differences: unknown[]) => ({ status: 'compared', reason: null, differences });
    const all = { circular_policy: pair([]), policy_rule: pair([{ field: 'threshold', left: 'a', right: 'b' }]), circular_rule: pair([]) };
    answer({ comparison: { value: { ...value, policy: side('limit: 20 lakh'), pairs: all }, reason: null } });
    wrap(<DemoDashboard />);
    expect(await screen.findByText('limit: 20 lakh')).toBeInTheDocument();
    expect(document.querySelector('[data-gutter="policy-rule"]')).toHaveAttribute('data-drift', 'true');
    expect(document.querySelector('[data-gutter="circular-policy"]')).toHaveTextContent('aligned');
  });

  it.each(['viewer', 'compliance', 'risk', 'it', 'analyst', 'approver'])('shows %s the stages without offering to move them', async (role) => {
    who.role = role;
    answer({ rollout: { value: { rule_id: 'R', version: 8, stage: 5 }, reason: null } });
    wrap(<DemoDashboard />);
    expect(await screen.findByText('25%')).toBeInTheDocument();
    expect(screen.queryAllByRole('button').map((b) => b.textContent)).toEqual(['Refresh']);
    expect(screen.queryByRole('link', { name: 'Open Admin' })).toBeNull();
    who.role = 'admin';
  });

  it('names no rule when none is in rollout', async () => {
    answer({});
    wrap(<DemoDashboard />);
    expect(await screen.findByRole('heading', { name: 'No rule in rollout' })).toBeInTheDocument();
    expect(screen.queryByText(/RULE-/)).toBeNull();
  });
});
