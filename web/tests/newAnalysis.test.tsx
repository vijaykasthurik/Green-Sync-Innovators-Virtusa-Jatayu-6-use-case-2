import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import NewAnalysis from '@/scenes/NewAnalysis';

const SHA = 'a'.repeat(64);
const POLICY = {
  sha256: SHA, name: 'Lending policy', version: 2, status: 'active', uploaded_at: '2026-01-02T00:00:00Z', uploaded_by: 'Admin',
  already_read: true, pages: 14, pages_needing_ocr: 0, clauses: 60, error: null,
};
const OFF = 'the check was started without a bank policy';
const plan = (on: boolean) => ({
  policy_included: on,
  pairs: {
    circular_policy: { will_run: on, reason: on ? null : OFF },
    circular_rule: { will_run: true, reason: null },
    policy_rule: { will_run: on, reason: on ? null : OFF },
  },
});
const UPLOAD = {
  token: 't-1', display_name: 'circular.pdf', size_bytes: 4000, sha256: 'b'.repeat(64), pages: 2, classified: 2,
  counts: { digital: 1, scanned: 1, mixed: 0, empty: 0 }, classify_done: true, classify_error: null, duplicate_of: null, stored_policy: null,
};

function show(policies: object[]) {
  const sent: FormData[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    if (u.endsWith('/api/runs')) sent.push(init?.body as FormData);
    const body = u.includes('/api/analysis/policies') ? { items: policies }
      : u.includes('/api/analysis/plan') ? plan(u.includes(SHA))
      : u.includes('/api/reference') ? { items: [], rules: [] }
      : u.includes('/api/uploads') ? UPLOAD
      : { run_id: 'r-1' };
    return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body, text: async () => JSON.stringify(body) };
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/new']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><NewAnalysis /></MemoryRouter>
    </QueryClientProvider>,
  );
  return sent;
}

afterEach(() => vi.restoreAllMocks());

const start = () => screen.getByRole('button', { name: /dive in/ });

it('takes the active stored policy, says it will not be read again, and sends that choice', async () => {
  const sent = show([POLICY]);
  expect(await screen.findByRole('radio', { name: /Lending policy/ })).toBeChecked();
  expect(screen.getByText('yes, and it will not be read again')).toBeInTheDocument();
  expect(start()).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Choose a circular PDF'), { target: { files: [new File(['x'], 'circular.pdf', { type: 'application/pdf' })] } });
  expect(await screen.findByText('validated')).toBeInTheDocument();
  expect(screen.getByText('1 of 2')).toBeInTheDocument(); // pages that need optical reading
  expect(await screen.findByText('3 of 3 comparisons will run.')).toBeInTheDocument();
  fireEvent.click(start());
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]?.get('policy_sha256')).toBe(SHA);
});

it('without a policy it names the comparisons that will not run, before the check can start', async () => {
  show([POLICY]);
  fireEvent.click(await screen.findByRole('radio', { name: /Go on without a policy/ }));
  await waitFor(() => expect(screen.getAllByText(`will not run: ${OFF}`)).toHaveLength(2));
  expect(start()).toBeDisabled();
  expect(document.querySelector('[data-pair="circular_rule"]')).toHaveTextContent('will run');
});

it('choosing to upload a policy without giving one does not pass for a policy', async () => {
  show([POLICY]);
  fireEvent.click(await screen.findByRole('radio', { name: /Upload a policy/ }));
  fireEvent.change(screen.getByLabelText('Choose a circular PDF'), { target: { files: [new File(['x'], 'circular.pdf', { type: 'application/pdf' })] } });
  expect(await screen.findByText('Add the policy file, or go on without one.')).toBeInTheDocument();
  expect(start()).toBeDisabled();
});
