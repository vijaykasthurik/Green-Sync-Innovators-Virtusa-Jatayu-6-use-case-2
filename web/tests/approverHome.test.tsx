import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import type { ChangeRow } from '@/api/types';
import ApproverHome from '@/scenes/ApproverHome';

const OWN = 'You started this check, so another approver must decide its changes.';

const row = (run_id: string, mine: boolean, over: Partial<ChangeRow['change']> = {}) =>
  ({
    run_id, run_name: `${run_id}.pdf`, run_by: 'Asha Analyst', run_by_me: mine, finished_at: null, draft: null,
    change: {
      id: 'CH-1', title: `Change from ${run_id}`, type_label: 'threshold', target: 'R-1', needs_approval: true, history: [],
      can_decide: !mine, cannot_decide_reason: mine ? OWN : null, evidence_quote: '', ...over,
    },
  }) as unknown as ChangeRow;

function show(items: ChangeRow[], unreadable: { run_id: string; display_name: string }[] = []) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => ({ items, unreadable }), text: async () => '',
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><ApproverHome /></MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

it('lists other people’s runs with undecided changes, and your own separately', async () => {
  const decided = [{ decision: 'approve' }] as unknown as ChangeRow['change']['history'];
  show([row('r-other', false), row('r-mine', true), row('r-done', false, { history: decided }), row('r-plain', false, { needs_approval: false })]);
  const yours = await screen.findByRole('region', { name: 'Ready for your decision' });
  expect(await within(yours).findByRole('heading', { name: 'Ready for your decision (2)' })).toBeInTheDocument();
  expect(await within(yours).findByText('Change from r-other')).toBeInTheDocument();
  expect(screen.getByText('2 changes wait for your decision.')).toBeInTheDocument();
  const others = screen.getByRole('region', { name: 'For another approver' });
  expect(within(others).getByText('Change from r-mine')).toBeInTheDocument();
  expect(within(others).getByText(new RegExp(OWN))).toBeInTheDocument();
  expect(screen.queryByText('Change from r-done')).toBeNull();
  // Without a reason for extra care it still waits for a decision, so it is listed.
  expect(within(yours).getByText('Change from r-plain')).toBeInTheDocument();
});

it('says so when changes are left out: a check it could not read, or a shortened list', async () => {
  show([row('r-other', false), ...Array.from({ length: 7 }, (_, i) => row(`r-mine-${i}`, true))], [{ run_id: 'r-bad', display_name: 'damaged.pdf' }]);
  expect(await screen.findByRole('alert')).toHaveTextContent('The result of damaged.pdf could not be read');
  expect(screen.getByRole('heading', { name: 'For another approver (7)' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Show all 7' })).toBeInTheDocument();
});
