import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { vi } from 'vitest';
import { BankPoliciesPanel } from '@/components/BankPoliciesPanel';

describe('BankPoliciesPanel', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders honest not-parsed state when clause_count is null', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          policies: [
            {
              sha256: 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890',
              short_sha: 'abcdef123456',
              name: 'KVB MSME Policy',
              filename: 'kvb_msme_policy.pdf',
              version: 1,
              status: 'active',
              uploaded_at: '2026-12-25T06:00:00+00:00',
              uploaded_by: 'Admin User',
              page_count: null,
              clause_count: null,
              parsed_at: null,
              embedding_backend: null,
              error: null,
              used_by_runs: ['r-001'],
            },
          ],
          active_sha256: 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890',
          has_any: true,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <BankPoliciesPanel />
      </QueryClientProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText('KVB MSME Policy')).toBeInTheDocument();
    });
    expect(screen.getByText('not parsed')).toBeInTheDocument();
    expect(screen.getByText('abcdef123456')).toBeInTheDocument();
    expect(screen.getByText('v1')).toBeInTheDocument();
  });
});
