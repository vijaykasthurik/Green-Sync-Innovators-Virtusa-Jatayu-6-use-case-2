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

it('shows the active stored policy, says it will not be read again, and sends that choice', async () => {
  const sent = show([POLICY]);
  expect(await screen.findByText('Lending policy')).toBeInTheDocument();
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

it('shows only stored policies with no upload or without-policy options', async () => {
  show([POLICY]);
  expect(await screen.findByText('Lending policy')).toBeInTheDocument();
  expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  expect(screen.queryByText(/Upload a policy/)).not.toBeInTheDocument();
  expect(screen.queryByText(/Go on without a policy/)).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Choose a policy PDF')).not.toBeInTheDocument();
});

it('when no policy is stored it asks for an admin and keeps start disabled', async () => {
  show([]);
  expect(await screen.findByText('No bank policy is stored yet. Ask an admin to upload one.')).toBeInTheDocument();
  expect(start()).toBeDisabled();
});

it('when all policies are withdrawn it says so distinctly', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const u = String(url);
    const body = u.includes('/api/analysis/policies') ? { items: [], all_withdrawn: true }
      : u.includes('/api/analysis/plan') ? plan(false)
      : { items: [], rules: [] };
    return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body, text: async () => JSON.stringify(body) };
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/new']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><NewAnalysis /></MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByText('All stored bank policies have been withdrawn. Ask an admin to upload or restore a policy.')).toBeInTheDocument();
  expect(start()).toBeDisabled();
});

it('when policy lookup fails it shows the failure instead of empty message', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const u = String(url);
    if (u.includes('/api/analysis/policies')) {
      const body = { detail: 'the policy store could not be read' };
      return { ok: false, status: 503, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body, text: async () => JSON.stringify(body) };
    }
    const body = u.includes('/api/analysis/plan') ? plan(false) : { items: [], rules: [] };
    return { ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body, text: async () => JSON.stringify(body) };
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/new']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><NewAnalysis /></MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByRole('alert')).toBeInTheDocument();
  expect(screen.getByText(/Something went wrong on our side/i)).toBeInTheDocument();
  expect(screen.queryByText(/No bank policy is stored yet/)).not.toBeInTheDocument();
});

it('when multiple policies are active, requires choosing one before starting and sends only that hash', async () => {
  const sha2 = 'c'.repeat(64);
  const second = { ...POLICY, sha256: sha2, name: 'MSME policy v1', version: 1, pages: 6, pages_needing_ocr: 2 };
  const sent = show([POLICY, second]);
  expect(await screen.findByText('Lending policy')).toBeInTheDocument();
  expect(screen.getByText('MSME policy v1')).toBeInTheDocument();
  expect(screen.getByText(/2 policies are active\. Select one policy above/i)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Choose a circular PDF'), { target: { files: [new File(['x'], 'circular.pdf', { type: 'application/pdf' })] } });
  expect(await screen.findByText('validated')).toBeInTheDocument();
  expect(start()).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: /Lending policy/ }));
  expect(await screen.findByText('3 of 3 comparisons will run.')).toBeInTheDocument();
  expect(start()).toBeEnabled();
  fireEvent.click(start());
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]?.get('policy_sha256')).toBe(SHA);
});
