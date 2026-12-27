import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import { BankPoliciesPanel } from '@/components/BankPoliciesPanel';

const SHA = 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('BankPoliciesPanel', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('hides hash from table, shows it in detail view with clauses, offsets, and thin-structure note', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/detail')) {
        return new Response(
          JSON.stringify({
            policy: {
              sha256: SHA,
              short_sha: 'abcdef123456',
              name: 'KVB MSME Policy',
              filename: 'kvb_msme_policy.pdf',
              version: 1,
              status: 'active',
              uploaded_at: '2026-12-25T06:00:00+00:00',
              uploaded_by: 'Admin User',
              page_count: 12,
              clause_count: 1,
              parsed_at: '2026-12-25T06:01:00+00:00',
              embedding_backend: 'bedrock',
              error: null,
              used_by_runs: ['r-001'],
              effective_date: '2026-04-01',
              parse_status: 'parsed',
              is_thin_structure: true,
            },
            clauses: [
              {
                clause_id: 'pol::chapter-3::9::a',
                heading_path: ['Chapter 3', '9', '(a) Collateral'],
                heading: '(a) Collateral',
                text: 'No collateral security for loans up to Rs 25 lakh.',
                page_start: 4,
                page_end: 4,
                char_start: 1020,
                char_end: 1072,
                requires_review: false,
                review_reasons: [],
              },
            ],
            events: [],
            analysis: {
              runs: [{ run_id: 'r-001', display_name: 'RBI Check 1', status: 'succeeded', created_at: '2026-12-26T00:00:00Z' }],
              matches: [],
              unmatched_clause_ids: ['pol::chapter-3::9::a'],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          policies: [
            {
              sha256: SHA,
              short_sha: 'abcdef123456',
              name: 'KVB MSME Policy',
              filename: 'kvb_msme_policy.pdf',
              version: 1,
              status: 'active',
              uploaded_at: '2026-12-25T06:00:00+00:00',
              uploaded_by: 'Admin User',
              page_count: 12,
              clause_count: null,
              parsed_at: null,
              embedding_backend: null,
              error: null,
              used_by_runs: ['r-001'],
              effective_date: null,
              parse_status: 'pending',
            },
          ],
          active_sha256: SHA,
          has_any: true,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    wrap(<BankPoliciesPanel />);
    await waitFor(() => {
      expect(screen.getByText('KVB MSME Policy')).toBeInTheDocument();
    });
    expect(screen.getByText('Not parsed')).toBeInTheDocument();
    expect(screen.getByText('v1')).toBeInTheDocument();
    // Hash is NOT in the table
    expect(screen.queryByText('abcdef123456')).toBeNull();

    await userEvent.click(screen.getByRole('button', { name: 'View clauses' }));
    expect(await screen.findByText('abcdef123456')).toBeInTheDocument();
    expect(screen.getAllByText('pol::chapter-3::9::a').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('chars 1020–1072')).toBeInTheDocument();
    expect(screen.getByText('Page 4')).toBeInTheDocument();
    expect(screen.getByText('Thin document structure observed')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /View analysis/i }));
    expect(await screen.findByText(/Untouched clauses/i)).toBeInTheDocument();
    expect(screen.getByText('RBI Check 1')).toBeInTheDocument();
  });

  it('shows failed stage and error reason instead of empty clause list', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/detail')) {
        return new Response(
          JSON.stringify({
            policy: {
              sha256: SHA,
              short_sha: 'abcdef123456',
              name: 'Broken Policy',
              filename: 'broken.pdf',
              version: 1,
              status: 'active',
              uploaded_at: '2026-12-25T06:00:00+00:00',
              uploaded_by: 'Admin User',
              page_count: null,
              clause_count: null,
              parsed_at: null,
              embedding_backend: null,
              error: 'Bedrock quota exceeded',
              used_by_runs: [],
              parse_status: 'failed',
            },
            clauses: [],
            events: [{ stage: 'index', status: 'error', page: null, detail: 'Bedrock quota exceeded' }],
            analysis: { runs: [], matches: [], unmatched_clause_ids: [] },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          policies: [
            {
              sha256: SHA,
              short_sha: 'abcdef123456',
              name: 'Broken Policy',
              filename: 'broken.pdf',
              version: 1,
              status: 'active',
              uploaded_at: '2026-12-25T06:00:00+00:00',
              uploaded_by: 'Admin User',
              page_count: null,
              clause_count: null,
              parsed_at: null,
              embedding_backend: null,
              error: 'Bedrock quota exceeded',
              used_by_runs: [],
              parse_status: 'failed',
            },
          ],
          active_sha256: SHA,
          has_any: true,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    wrap(<BankPoliciesPanel />);
    await waitFor(() => expect(screen.getByText('Parse failed')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'View clauses' }));
    expect(await screen.findByText(/Parsing failed at stage "index"/i)).toBeInTheDocument();
    expect(screen.getByText('Bedrock quota exceeded')).toBeInTheDocument();
  });
});
