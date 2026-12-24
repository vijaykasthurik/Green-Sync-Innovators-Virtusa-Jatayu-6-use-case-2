import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { UsersPage, type DemoUsersResponse } from '@/scenes/users';
import { NOT_REPORTED } from '@/ui/kit';

const SAMPLE_DATA: DemoUsersResponse = {
  ruleId: 'RULE-MSE-COLLATERAL-01',
  stage: 25,
  activeVersion: 4,
  previousVersion: 3,
  users: [
    {
      userId: 'user-1',
      name: 'Asha Menon',
      customerId: 'CUST-10001',
      segment: 'MSE',
      current: {
        decision: 'Collateral-free up to ₹25L',
        ruleId: 'RULE-MSE-COLLATERAL-01',
        ruleVersion: 4,
        inCohort: true,
        stage: 25,
        quote: 'collateral free loans up to 25 lakh',
        sourceRef: 'RBI/2026-27/118',
        page: 4,
      },
    },
    {
      userId: 'user-2',
      name: 'Rahul Iyer',
      customerId: 'CUST-10002',
      segment: 'MSE',
      current: {
        decision: 'Collateral-free up to ₹25L',
        ruleId: 'RULE-MSE-COLLATERAL-01',
        ruleVersion: 4,
        inCohort: true,
        stage: 25,
        quote: 'collateral free loans up to 25 lakh',
        sourceRef: 'RBI/2026-27/118',
        page: 4,
      },
    },
    {
      userId: 'user-3',
      name: 'Fatima Sheikh',
      customerId: 'CUST-10003',
      segment: 'MSE',
      current: {
        decision: null,
        unavailableReason: null,
        ruleId: 'RULE-MSE-COLLATERAL-01',
        ruleVersion: 3,
        inCohort: false,
        stage: 25,
        quote: 'collateral free loans up to 20 lakh',
        sourceRef: 'RBI/2024-25/042',
        page: 2,
      },
    },
    {
      userId: 'user-4',
      name: 'Joseph Thomas',
      customerId: 'CUST-10004',
      segment: 'MSE',
      current: {
        decision: 'Collateral-free up to ₹20L',
        ruleId: 'RULE-MSE-COLLATERAL-01',
        ruleVersion: 3,
        inCohort: false,
        stage: 25,
        quote: 'collateral free loans up to 20 lakh',
        sourceRef: 'RBI/2024-25/042',
        page: 2,
      },
    },
    {
      userId: 'user-5',
      name: 'Priya Nair',
      customerId: 'CUST-10005',
      segment: 'MSE',
      current: {
        decision: 'Collateral-free up to ₹20L',
        ruleId: 'RULE-MSE-COLLATERAL-01',
        ruleVersion: 3,
        inCohort: false,
        stage: 25,
        quote: 'collateral free loans up to 20 lakh',
        sourceRef: 'RBI/2024-25/042',
        page: 2,
      },
    },
  ],
};

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('UsersPage (E1)', () => {
  it('renders all five users with cohort split and quotes', () => {
    renderWithQuery(<UsersPage initialData={SAMPLE_DATA} />);
    expect(screen.getByText('Asha Menon')).toBeInTheDocument();
    expect(screen.getByText('Priya Nair')).toBeInTheDocument();
    expect(screen.getAllByText('IN COHORT')).toHaveLength(2);
    expect(screen.getAllByText('CONTROL')).toHaveLength(3);
    expect(screen.getByText(NOT_REPORTED)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Report an issue for Asha Menon' })).toBeInTheDocument();
  });

  it('marks only cards that changed cohort membership when the stage advances', async () => {
    const promotedData: DemoUsersResponse = {
      ...SAMPLE_DATA,
      stage: 50,
      users: SAMPLE_DATA.users.map((u) =>
        u.userId === 'user-3'
          ? { ...u, current: { ...u.current, inCohort: true, ruleVersion: 4, stage: 50, decision: 'Collateral-free up to ₹25L' } }
          : { ...u, current: { ...u.current, stage: 50 } },
      ),
    };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => promotedData,
    });
    vi.stubGlobal('fetch', fetchMock);

    const { qc, rerender } = renderWithQuery(<UsersPage initialData={SAMPLE_DATA} rolloutStage={25} />);
    rerender(
      <QueryClientProvider client={qc}>
        <UsersPage initialData={SAMPLE_DATA} rolloutStage={50} />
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

    renderWithQuery(<UsersPage />);
    await waitFor(() => {
      expect(screen.getByText('Decision engine is offline for maintenance')).toBeInTheDocument();
    });
  });
});
