import * as RTooltip from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Role } from '@/auth/access';
import { AuthProvider } from '@/auth/AuthContext';
import DraftsPage from '@/scenes/DraftsPage';
import SignGate2Page from '@/scenes/SignGate2Page';
import ViewerHome from '@/scenes/ViewerHome';

const sent: { url: string; body: unknown }[] = [];

function open(role: Role, ui: React.ReactNode, answers: Record<string, unknown>, url = '/') {
  sent.length = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    if (init?.body) sent.push({ url: path, body: JSON.parse(String(init.body)) });
    const key = Object.keys(answers).find((k) => path.startsWith(k));
    const body = path.startsWith('/api/auth/session')
      ? { user: { id: `u-${role}`, email: 'a@bank.test', name: 'Asha', role }, csrf: 'x' }
      : key ? answers[key] : {};
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AuthProvider>
          <RTooltip.Provider>
            <Routes>
              <Route path="/sign/:rule/:version" element={ui} />
              <Route path="*" element={ui} />
            </Routes>
          </RTooltip.Provider>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const signature = (leg: string, name: string, decision = 'approve') => ({
  leg, decision, reason: 'read it', destination: null, actor: `u-${leg}`, actor_name: name, signed_at: '2026-12-25T10:00:00Z',
});
const BACKTEST = {
  compared_with: 7, rows: 400, changed: 12, changed_pct: 3, indeterminate: 0, affected_customers: 11, affected_applications: 12,
  stricter: 0, looser: 12, unclassified: 0, ran_at: '2026-12-25T10:00:00Z', blocked_by: [] as string[],
};
const waiting = (signatures: ReturnType<typeof signature>[], over: object = {}, item: object = {}) => ({
  '/api/gate2/waiting': {
    items: [{
      rule_id: 'R', version: 9, status: 'draft', dsl: 'IF a > 2 THEN b = TRUE', created_at: '', created_by: 'u', has_backtest: true, backtest_summary: BACKTEST,
      gate2: {
        rule_id: 'R', version: 9, status: 'waiting', signatures,
        waiting_for: ['compliance', 'risk', 'it'].filter((l) => !signatures.some((s) => s.leg === l)), ...over,
      },
      ...item,
    }],
  },
});

afterEach(() => vi.unstubAllGlobals());

describe('the signing screen', () => {
  it.each([['compliance', 'Compliance'], ['risk', 'Risk'], ['it', 'IT']] as [Role, string][])(
    'offers %s only their own leg and shows who has signed', async (role, name) => {
      const other = role === 'risk' ? 'it' : 'risk';
      open(role, <SignGate2Page />, waiting([signature(other, 'Rohan')]), '/sign/R/9');
      expect(await screen.findByRole('button', { name: `Sign the ${name} leg` })).toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: /^Sign the/ })).toHaveLength(1);
      const card = (leg: string) => document.querySelector(`[data-leg="${leg}"]`) as HTMLElement;
      expect(within(card(role)).getByText('your leg')).toBeInTheDocument();
      expect(within(card(other)).getByText('Signed by Rohan')).toBeInTheDocument();
      expect(within(card(other)).getByText(/2[56] Dec/)).toBeInTheDocument();
      const third = ['compliance', 'risk', 'it'].find((l) => l !== role && l !== other) ?? '';
      expect(within(card(third)).getByText('Not signed yet')).toBeInTheDocument();
    });

  it('shows the backtest as facts, and why a version may not go on', async () => {
    const seen = waiting([], {}, { backtest_summary: { ...BACKTEST, blocked_by: ['the clause was not found'] } });
    open('risk', <SignGate2Page />, seen, '/sign/R/9');
    expect(await screen.findByText('12 (3%)')).toBeInTheDocument();
    expect(screen.getByText(/may not go to shadow yet: the clause was not found/)).toBeInTheDocument();
  });

  it.each([
    [{ backtest_refused: 'the history could not be replayed' }, /gave no result: the history could not be replayed/],
    [{}, /No backtest has been run for this version yet/],
  ])('tells a backtest without a result from one never run', async (over, text) => {
    const seen = waiting([], {}, { has_backtest: false, backtest_summary: null, ...over });
    open('risk', <SignGate2Page />, seen, '/sign/R/9');
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('tells the author who rejected a draft, and why', async () => {
    open('analyst', <DraftsPage />, { ...waiting([signature('risk', 'Rohan', 'reject')], { status: 'rejected' }), '/api/rules': { items: [] } }, '/drafts');
    expect(await screen.findByText('rejected')).toBeInTheDocument();
    expect(screen.getByText(/Rejected by Rohan \(risk\): “read it”/)).toBeInTheDocument();
  });

  it('takes the controls away once the leg is signed', async () => {
    open('risk', <SignGate2Page />, waiting([signature('risk', 'Asha')]), '/sign/R/9');
    expect(await screen.findByText('Signed by you')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /sign the|reject/i })).toBeNull();
  });

  it('takes the controls away when another leg rejected the version', async () => {
    open('it', <SignGate2Page />, waiting([signature('risk', 'Rohan', 'reject')], { status: 'rejected', waiting_for: [] }), '/sign/R/9');
    expect(await screen.findByText('Rejected by Rohan')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /sign the|reject/i })).toBeNull();
  });

  it('rejects to a destination the API knows', async () => {
    open('it', <SignGate2Page />, waiting([]), '/sign/R/9');
    await userEvent.type(await screen.findByLabelText('Reason'), 'wrong field');
    await userEvent.selectOptions(screen.getByLabelText('Rejection destination'), 'extraction');
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }));
    expect(sent).toEqual([{ url: '/api/gate2/R/9/sign', body: { leg: 'it', decision: 'reject', reason: 'wrong field', destination: 'extraction' } }]);
  });
});

it('a viewer has a home with nothing to press', async () => {
  const run = {
    run_id: 'r-1', check_id: 'c', display_name: 'circular.pdf', status: 'succeeded', status_label: 'Finished', created_at: '2026-12-25T10:00:00Z',
    created_by: 'Asha Analyst', created_by_me: false, pages: 2,
  };
  open('viewer', <ViewerHome />, {
    '/api/runs': { items: [run], total: 1, page: 1, page_size: 100 },
    '/api/rules': { items: [{ rule_id: 'R-1', subject: 'Collateral', live_version: 8, live_share: 5, latest_version: 9, latest_status: 'draft' }] },
  });
  expect(await screen.findByRole('link', { name: 'Open circular.pdf' })).toHaveAttribute('href', '/runs/r-1');
  expect(await screen.findByText(/v8 is live for 5% of customers · newest is v9 \(draft\)/)).toBeInTheDocument();
  expect(screen.queryAllByRole('button')).toEqual([]);
});
