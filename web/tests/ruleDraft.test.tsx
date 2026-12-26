import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RuleDraft, RunSummary } from '@/api/types';
import { RuleDraftPanel } from '@/scenes/review/RuleDraftPanel';
import { RulesUsed } from '@/scenes/review/RulesUsed';

const fetchMock = vi.fn();

const OFFER: RuleDraft = {
  change_id: 'CH-002',
  finding_id: 'F-001',
  state: 'offered',
  rule_id: 'RULE-X',
  version: 8,
  dsl: 'IF facility_amount > 2000000 THEN require_collateral = TRUE',
  parent_version: 7,
  parent_dsl: 'IF facility_amount > 500000 THEN require_collateral = TRUE',
  source_circular: 'RBI-1',
  source_quote: 'no collateral up to 20 lakh',
  can_create: true,
};

function show(body: RuleDraft | { code: string; message: string }, status = 200) {
  fetchMock.mockImplementation(() =>
    Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RuleDraftPanel runId="r-1" changeId="CH-002" />
    </QueryClientProvider>,
  );
}

const posts = () =>
  fetchMock.mock.calls
    .map(([url, init]) => ({ url: url as string, ...(init as { method: string; body?: string }) }))
    .filter((c) => c.method === 'POST');

describe('RuleDraftPanel', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it('creates nothing until a person confirms, then sends exactly what was shown', async () => {
    show(OFFER);
    expect(await screen.findByText(/not created yet/)).toBeInTheDocument();
    expect(screen.getByText(OFFER.dsl as string)).toBeInTheDocument();
    expect(posts()).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: 'Create this draft' }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]?.url).toBe('/api/runs/r-1/changes/CH-002/draft');
    expect(JSON.parse(posts()[0]?.body ?? '')).toEqual({ dsl: OFFER.dsl, parent_version: 7 });
  });

  it('says the change was accepted, that no draft exists, and why', async () => {
    show({ ...OFFER, state: 'refused', dsl: null, can_create: false, reason: 'The circular gives a choice.' });
    expect(await screen.findByText('The change was accepted. No rule draft could be generated.')).toBeInTheDocument();
    expect(screen.getByText('The circular gives a choice.')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('shows an unanswered question as a failure, not as a refusal', async () => {
    show({ ...OFFER, state: 'unavailable', dsl: null, can_create: false, reason: 'The rule store could not be read.' });
    expect(await screen.findByRole('alert')).toHaveTextContent('The rule store could not be read.');
    expect(screen.queryByText(/No rule draft could be generated/)).not.toBeInTheDocument();
  });

  it('shows a failed request as not known', async () => {
    show({ code: 'busy', message: 'The service is busy.' }, 503);
    expect(await screen.findByRole('alert')).toHaveTextContent('is not known: The service is busy.');
  });

  it('shows the API reason instead of a button when the API says this person cannot', async () => {
    show({ ...OFFER, can_create: false, cannot_create_reason: 'Your role cannot create rule drafts.' });
    expect(await screen.findByText('Your role cannot create rule drafts.')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('shows a created draft without offering a second one', async () => {
    show({ ...OFFER, state: 'created', can_create: false, rule_status: 'draft', created_at: '2026-12-25T10:00:00Z' });
    expect(await screen.findByText('Rule draft created')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});

describe('RulesUsed', () => {
  const base: RunSummary['reference'] = { policy_included: false, rules_included: true };

  it('tells none, not recorded, and a list apart', () => {
    const { rerender } = render(
      <RulesUsed reference={{ ...base, rules_reason: 'there are no live rules in the rule store', rules_used: [] }} />,
    );
    expect(screen.getByRole('status')).toHaveTextContent('no live rule: there are no live rules in the rule store');
    rerender(<RulesUsed reference={base} />);
    expect(screen.getByText(/were not recorded/)).toBeInTheDocument();
    rerender(<RulesUsed reference={{ ...base, rules_used: [{ rule_id: 'RULE-X', version: 8, share: 5 }] }} />);
    expect(screen.getByText('RULE-X v8')).toBeInTheDocument();
    expect(screen.getByText(/live for 5% of customers/)).toBeInTheDocument();
  });
});
