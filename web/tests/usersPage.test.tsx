import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { UsersPage, type CurrentOut, type DemoUserSummary } from '@/scenes/users';
import { NOT_REPORTED } from '@/ui/kit';

const SUMMARIES: DemoUserSummary[] = [
  { user_id: 'user-1', name: 'Asha Menon', customer_id: 'CUST-10001', segment: 'MSE', in_cohort: true, current_stage: 25 },
  { user_id: 'user-2', name: 'Rahul Iyer', customer_id: 'CUST-10002', segment: 'MSE', in_cohort: true, current_stage: 25 },
  { user_id: 'user-3', name: 'Fatima Sheikh', customer_id: 'CUST-10003', segment: 'MSE', in_cohort: false, current_stage: 25 },
  { user_id: 'user-4', name: 'Joseph Thomas', customer_id: 'CUST-10004', segment: 'MSE', in_cohort: false, current_stage: 25 },
  { user_id: 'user-5', name: 'Priya Nair', customer_id: 'CUST-10005', segment: 'MSE', in_cohort: false, current_stage: 25 },
];

// Fixtures mirror src/contracts/rule.py:61 (Decision object inside BankDecision).
const DECISIONS: Record<string, CurrentOut> = {
  'user-1': {
    user_id: 'user-1',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    note: null,
    current: {
      decision: {
        outcome: 'require_collateral=false',
        rule_id: 'RULE-MSE-COLLATERAL-01',
        rule_version: 4,
        matched: true,
        reason: 'Facility amount is within the collateral-free threshold',
      },
      effect: 'require_collateral=false',
      application_id: 'APP-001',
      rule_id: 'RULE-MSE-COLLATERAL-01',
      rule_version: 4,
      in_rollout: true,
      source_quote: 'collateral free loans up to 25 lakh',
      source_circular: 'RBI/2026-27/118',
      source_note: null,
    },
  },
  'user-2': {
    user_id: 'user-2',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    note: null,
    current: {
      decision: {
        outcome: 'indeterminate',
        rule_id: 'RULE-MSE-COLLATERAL-01',
        rule_version: 4,
        matched: false,
        reason: 'Borrower segment field missing from application payload',
      },
      effect: 'indeterminate',
      application_id: 'APP-002',
      rule_id: 'RULE-MSE-COLLATERAL-01',
      rule_version: 4,
      in_rollout: true,
      source_quote: null,
      source_circular: 'RBI/2026-27/118',
      source_note: 'No circular quote recorded for this decision',
    },
  },
  'user-3': {
    user_id: 'user-3',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    note: 'No mock bank application evaluated for this borrower',
    current: null,
  },
  'user-4': {
    user_id: 'user-4',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    note: null,
    current: null,
  },
  'user-5': {
    user_id: 'user-5',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    note: null,
    current: {
      decision: {
        outcome: 'no_match',
        rule_id: 'RULE-MSE-COLLATERAL-01',
        rule_version: 3,
        matched: false,
        reason: 'Application amount exceeds 20 lakh ceiling',
      },
      effect: 'no_match',
      application_id: 'APP-005',
      rule_id: 'RULE-MSE-COLLATERAL-01',
      rule_version: 3,
      in_rollout: false,
      source_quote: 'collateral free loans up to 20 lakh',
      source_circular: 'RBI/2024-25/042',
      source_note: null,
    },
  },
};

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('UsersPage (E1)', () => {
  it('offers no report button to someone who may not report', () => {
    renderWithQuery(<UsersPage initialUsers={SUMMARIES} initialDecisions={DECISIONS} />);
    expect(screen.queryByRole('button', { name: /report an issue/i })).toBeNull();
  });

  it('renders Decision objects, distinguishes no_match vs indeterminate, and keeps null states separate', () => {
    renderWithQuery(<UsersPage initialUsers={SUMMARIES} initialDecisions={DECISIONS} onReportIssue={vi.fn()} />);

    expect(screen.getByText('Asha Menon')).toBeInTheDocument();
    expect(screen.getByText('Priya Nair')).toBeInTheDocument();
    expect(screen.getAllByText('IN COHORT')).toHaveLength(2);
    expect(screen.getAllByText('CONTROL')).toHaveLength(3);

    // Decision object fields rendered cleanly (no React #31 crash)
    expect(screen.getByText('require_collateral=false')).toBeInTheDocument();
    expect(screen.getByText('Facility amount is within the collateral-free threshold')).toBeInTheDocument();
    expect(screen.getByText('Matched')).toBeInTheDocument();
    expect(screen.getAllByText('Not matched')).toHaveLength(2);

    // Reserved outcomes clearly distinguished
    expect(screen.getByText('Indeterminate — the rule could not be evaluated')).toBeInTheDocument();
    expect(screen.getByText('Borrower segment field missing from application payload')).toBeInTheDocument();
    expect(screen.getByText("No match — the rule's condition did not match this application")).toBeInTheDocument();
    expect(screen.getByText('Application amount exceeds 20 lakh ceiling')).toBeInTheDocument();

    // Distinct missing states
    expect(screen.getByText('No circular quote recorded for this decision')).toBeInTheDocument();
    expect(screen.getByText('No mock bank application evaluated for this borrower')).toBeInTheDocument();
    // Fallback NOT_REPORTED only when neither value nor reason was supplied (user-4)
    expect(screen.getByText(NOT_REPORTED)).toBeInTheDocument();

    expect(screen.getByRole('button', { name: 'Report an issue for Asha Menon' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Report an issue for Fatima Sheikh' })).toBeDisabled();
  });

  it('marks only cards that changed cohort membership when the stage advances', async () => {
    const promotedSummaries = SUMMARIES.map((u) =>
      u.user_id === 'user-3' ? { ...u, in_cohort: true, current_stage: 50 } : { ...u, current_stage: 50 },
    );
    const promotedDecisions: Record<string, CurrentOut> = {
      ...DECISIONS,
      'user-3': {
        user_id: 'user-3',
        rule_id: 'RULE-MSE-COLLATERAL-01',
        note: null,
        current: {
          decision: {
            outcome: 'require_collateral=false',
            rule_id: 'RULE-MSE-COLLATERAL-01',
            rule_version: 4,
            matched: true,
            reason: 'Facility amount is within the collateral-free threshold',
          },
          effect: 'require_collateral=false',
          application_id: 'APP-003',
          rule_id: 'RULE-MSE-COLLATERAL-01',
          rule_version: 4,
          in_rollout: true,
          source_quote: 'collateral free loans up to 25 lakh',
          source_circular: 'RBI/2026-27/118',
          source_note: null,
        },
      },
    };

    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url.startsWith('/api/demo/users')) {
        return {
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => promotedSummaries,
        };
      }
      const match = /\/api\/mockbank\/user\/([^/]+)\/current/.exec(url);
      const uid = match?.[1] ?? '';
      return {
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => promotedDecisions[uid],
      };
    });
    vi.stubGlobal('fetch', fetchMock);

    const { qc, rerender } = renderWithQuery(
      <UsersPage initialUsers={SUMMARIES} initialDecisions={DECISIONS} rolloutStage={25} />,
    );
    rerender(
      <QueryClientProvider client={qc}>
        <UsersPage initialUsers={SUMMARIES} initialDecisions={DECISIONS} rolloutStage={50} />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(document.querySelector('[data-user-card="user-3"]')).toHaveAttribute('data-stage-changed', 'true');
    });
    expect(document.querySelector('[data-user-card="user-1"]')).toHaveAttribute('data-stage-changed', 'false');
    expect(document.querySelector('[data-user-card="user-4"]')).toHaveAttribute('data-stage-changed', 'false');
  });

  it('renders API failure message instead of an empty screen', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ code: 'unavailable', message: 'Decision engine is offline for maintenance' }),
      }),
    );

    renderWithQuery(<UsersPage rolloutStage={5} />);
    await waitFor(() => {
      expect(screen.getByText('Decision engine is offline for maintenance')).toBeInTheDocument();
    });
  });
});
