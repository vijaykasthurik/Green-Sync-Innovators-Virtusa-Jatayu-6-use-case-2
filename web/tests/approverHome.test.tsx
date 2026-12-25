import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import type { RunList } from '@/api/types';
import ApproverHome from '@/scenes/ApproverHome';

const run = (run_id: string, created_by_me: boolean, changes_pending: number) =>
  ({
    run_id, check_id: run_id, display_name: `${run_id}.pdf`, status: 'succeeded', created_by: 'Asha Analyst', created_by_me,
    counts: { changes_pending },
  }) as RunList['items'][number];

function show(items: RunList['items'], total = items.length) {
  const body: RunList = { items, total, page: 1, page_size: 100 };
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body, text: async () => '',
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><ApproverHome /></MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

it('lists other people’s runs with undecided changes, and your own separately', async () => {
  show([run('r-other', false, 3), run('r-mine', true, 2), run('r-done', false, 0)]);
  expect(await screen.findByText('Ready for your decision (1)')).toBeInTheDocument();
  expect(screen.getByText('r-other.pdf')).toBeInTheDocument();
  expect(screen.getByText(/3 undecided/)).toBeInTheDocument();
  expect(screen.getByText('Your own runs (1)')).toBeInTheDocument();
  expect(screen.queryByText('r-done.pdf')).toBeNull();
});

it('says when older runs are left out', async () => {
  show([run('r-other', false, 1)], 140);
  expect(await screen.findByText(/newest 1 of 140 completed runs/)).toBeInTheDocument();
});
