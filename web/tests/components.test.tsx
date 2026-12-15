import * as RTooltip from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MotionConfig } from 'framer-motion';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import digital from './fixtures/digital-events.json';
import type { Comparison, RequirementRow, UiEvent } from '@/api/types';
import { ComparisonPill, NumbersPill, ReqStatus } from '@/components/results/statusPills';
import { RequirementsTable } from '@/components/results/RequirementsTable';
import { CompareDiagram, DebateRows, PageGrid, PipelineRibbon, RolesPanel } from '@/components/run/Live';
import { EmptyState, ErrorCard, LoadingBlock } from '@/components/ui';
import { fmtDuration } from '@/lib/format';
import { initialState, reduce } from '@/lib/runState';
import { ROLES } from '@/lib/vocab';

function wrap(ui: ReactNode) {
  const qc = new QueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <MotionConfig reducedMotion="always">
          <RTooltip.Provider>{ui}</RTooltip.Provider>
        </MotionConfig>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const done = reduce(initialState(), digital as UiEvent[]);

describe('vocabulary and honesty', () => {
  it('status pills use plain words, never internal names', () => {
    wrap(
      <>
        <ReqStatus r={{ status: 'needs_review', status_label: 'Needs your review — readers disagree', status_tooltip: 'x' }} />
        <ReqStatus r={{ status: 'set_aside', status_label: 'Set aside — wording could not be found in the circular', status_tooltip: 'x' }} />
        <NumbersPill r={{ numbers: 'match', numbers_label: 'Numbers checked twice' }} />
      </>,
    );
    expect(screen.getByText('Needs your review')).toBeInTheDocument();
    expect(screen.getByText('Set aside')).toBeInTheDocument();
    expect(screen.getByText('Numbers checked twice')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/DISPUTED|QUARANTINED|VERIFIED|_/);
  });

  it('"Not checked" (grey, dashed) never looks like "No differences" (green)', () => {
    const base: Omit<Comparison, 'state'> = { key: 'circular_policy', label: 'x', state_label: '', tooltip: 't', differences: 0, compared: 0, not_compared: 3, reasons: [] };
    wrap(
      <>
        <ComparisonPill c={{ ...base, state: 'not_checked' }} />
        <ComparisonPill c={{ ...base, state: 'no_differences', compared: 3, not_compared: 0 }} />
      </>,
    );
    const nc = screen.getByText('Not checked').closest('span.rounded-full') as HTMLElement;
    const nd = screen.getByText('No differences').closest('span.rounded-full') as HTMLElement;
    expect(nc.className).toContain('border-dashed');
    expect(nc.className).not.toContain('text-success');
    expect(nd.className).toContain('text-success');
    expect(nd.className).not.toContain('border-dashed');
  });

  it('the roles panel lists every role with code/AI and never a model or provider name', () => {
    wrap(<RolesPanel state={done} />);
    for (const r of ROLES) expect(screen.getByText(r.name)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/typhoon|nvidia|ocria|rapidocr|doctr|ollama|gpt|llama/i);
  });

  it('durations are formatted from real seconds', () => {
    expect(fmtDuration(325.9)).toBe('5 min 26 s');
    expect(fmtDuration(null)).toBe('—');
  });
});

describe('live components render from real events', () => {
  it('ribbon shows all seven stages done', () => {
    wrap(<PipelineRibbon state={done} />);
    expect(screen.getAllByRole('listitem')).toHaveLength(7);
    expect(screen.getByLabelText('Read: done')).toBeInTheDocument();
    expect(screen.getByLabelText('Suggested changes: done')).toBeInTheDocument();
  });

  it('page grid counts pages from events', () => {
    wrap(<PageGrid state={done} />);
    expect(screen.getByText('Page 2 of 2')).toBeInTheDocument();
    expect(screen.getAllByLabelText(/Page \d: digital text/)).toHaveLength(2);
  });

  it('second opinion rows and comparison diagram', () => {
    wrap(
      <>
        <DebateRows state={done} />
        <CompareDiagram state={done} />
      </>,
    );
    expect(screen.getAllByText(/Disputed item \d/)).toHaveLength(6);
    expect(screen.getAllByText('Not checked').length).toBeGreaterThanOrEqual(2);
  });
});

describe('states', () => {
  it('loading, empty and error states', async () => {
    const retry = vi.fn();
    wrap(
      <>
        <LoadingBlock label="Loading results" />
        <EmptyState title="No checks yet." />
        <ErrorCard message="The service cannot be reached." onRetry={retry} technical="ConnectError" />
      </>,
    );
    expect(screen.getByRole('status')).toHaveTextContent('Loading results');
    expect(screen.getByText('No checks yet.')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('The service cannot be reached.');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.queryByText('ConnectError')).not.toBeInTheDocument(); // technical details stay collapsed
  });

  it('requirements table filters and opens a row with the keyboard', async () => {
    const rows: RequirementRow[] = [
      { id: 'F-001', status: 'needs_review', status_label: 'Needs your review — readers disagree', status_tooltip: 't', title: 'Collateral', quote: 'q1', page: 1, clause: 'Clause 3(a)', source: 'digital', numbers: 'match', numbers_label: 'Numbers checked twice', wording_found: true, needs_approval: true, scanned_double_check: false },
      { id: 'S-001', status: 'set_aside', status_label: 'Set aside', status_tooltip: 't', title: 'Other', quote: 'q2', page: null, clause: null, source: null, numbers: 'not_checked', numbers_label: 'Not checked', wording_found: false, needs_approval: false, scanned_double_check: false },
    ];
    const onOpen = vi.fn();
    wrap(<RequirementsTable rows={rows} onOpen={onOpen} />);
    await act(async () => undefined);
    await userEvent.click(screen.getByRole('button', { name: /Set aside/ }));
    expect(screen.queryByText('Collateral')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /^All/ }));
    const row = screen.getByText('Collateral').closest('[role="row"]') as HTMLElement;
    row.focus();
    await userEvent.keyboard('{Enter}');
    expect(onOpen).toHaveBeenCalledWith('F-001');
  });
});

describe('reduced motion', () => {
  it('global CSS collapses animations when the user prefers reduced motion', async () => {
    const { readFileSync } = await import('node:fs');
    const css = readFileSync(`${process.cwd()}/src/styles.css`, 'utf8');
    expect(css).toMatch(/prefers-reduced-motion: reduce[\s\S]*animation-duration: 0\.001ms/);
  });

  it('framer-motion is configured to respect the user setting app-wide', async () => {
    const main = await import('../src/main.tsx?raw');
    expect(main.default).toContain('<MotionConfig reducedMotion="user">');
  });
});
