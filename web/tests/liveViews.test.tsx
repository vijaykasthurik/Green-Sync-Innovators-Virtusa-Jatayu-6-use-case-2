import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import { MemoryRouter } from 'react-router-dom';
import { buildAgentRecords, type AgentRecord } from '@/lib/agentRegistry';
import { LiveMap } from '@/scenes/LiveMap';
import { AgentPanel } from '@/scenes/AgentPanel';
import { GapWorkbench, humanLocation, LiveWorkbench } from '@/scenes/LiveWorkbench';
import { RunHeader } from '@/scenes/RunHeader';
import { initialState, reduce } from '@/lib/runState';
import type { UiEvent } from '@/api/types';

function makeAgent(partial: Partial<AgentRecord>): AgentRecord {
  return {
    slot: 'a1',
    role: 'Extractor',
    status: 'pending',
    startedAt: null,
    endedAt: null,
    lastEvent: null,
    eventCount: 0,
    description: '',
    progress: null,
    ...partial,
  };
}

const ev = (seq: number, kind: string, more: Partial<UiEvent> = {}): UiEvent => ({
  seq, ts: '2026-12-27T15:00:00Z', stage: 'opinion', kind, status: 'progress', message: kind, role: 'x', page: null, clause: null, detail: {}, ...more,
});

describe('LiveMap', () => {
  it('is quiet and all waiting before anything is reported', () => {
    const { container } = render(<LiveMap state={initialState()} events={[]} picked={null} onPick={() => {}} />);
    expect(screen.getByText(/Backend is quiet/i)).toBeInTheDocument();
    expect(container.querySelectorAll('[data-state="waiting"]').length).toBe(14);
  });

  it('keeps A1 and A2 in separate lanes', () => {
    const { container } = render(<LiveMap state={initialState()} events={[]} picked={null} onPick={() => {}} />);
    expect(container.querySelector('[data-lane="a1"] [data-map-node="a2"]')).toBeNull();
    expect(container.querySelector('[data-lane="a2"] [data-map-node="a1"]')).toBeNull();
    expect(container.querySelector('[data-lane="a1"] [data-map-node="a1"]')).not.toBeNull();
  });
});

describe('AgentPanel', () => {
  it('shows A3\'s argument on A4, and says what the record does not keep', () => {
    const events = [
      ev(1, 'debate_requested', { clause: 'D1' }),
      ev(2, 'advocate_done', { clause: 'D1', detail: { argument: 'It applies to banks.' } }),
      ev(3, 'challenger_done', { clause: 'D1', detail: { argument: '' } }),
    ];
    render(<AgentPanel id="a4" state={reduce(initialState(), events)} events={events} obligations={[]} onClose={() => {}} />);
    expect(screen.getByText('It applies to banks.')).toBeInTheDocument();
    expect(screen.getByText('The text was not recorded.')).toBeInTheDocument();
    expect(screen.getByText(/does not store what A4 was given/)).toBeInTheDocument();
  });
});

describe('GapWorkbench & humanLocation', () => {
  it('handles non-string values safely in humanLocation', () => {
    expect(humanLocation({ clause: 'Clause 8' }, 2)).toEqual({ label: 'page 2', raw: null });
    expect(humanLocation('UPLOAD-abc::clause-3', 1)).toEqual({
      label: 'Clause 3 · page 1',
      raw: 'UPLOAD-abc::clause-3',
    });
  });

  it('renders coverage_checked object clauses without crashing', () => {
    const state = { ...initialState(), coverage: { flagged: 1, done: true } };
    const events: UiEvent[] = [
      {
        seq: 180,
        ts: '2026-12-24T15:40:00Z',
        stage: 'readers',
        kind: 'coverage_checked',
        status: 'progress',
        message: 'Coverage checked',
        role: 'reader',
        page: null,
        clause: null,
        detail: {
          clauses: [
            {
              clause: 'Clause 8',
              page: 2,
              quote: 'These Directions shall come into force with immediate effect.',
            },
          ],
        },
      },
    ];
    render(<GapWorkbench state={state} events={events} />);
    expect(screen.getByText(/Clause 8 · page 2/i)).toBeInTheDocument();
    expect(screen.getByText(/immediate effect/i)).toBeInTheDocument();
  });
});

describe('Honesty fixes (failed downstream stages, IngestWorkbench pages, RunHeader audit)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('marks downstream stages skipped ("Did not run") instead of "Not run yet" when run fails', () => {
    const failedEvents: UiEvent[] = [
      { seq: 1, ts: '2026-12-27T15:21:53Z', stage: 'run', kind: 'run_queued', status: 'queued', message: 'Queued', role: 'run', page: null, clause: null, detail: {} },
      { seq: 2, ts: '2026-12-27T15:21:55Z', stage: 'run', kind: 'run_started', status: 'started', message: 'Started', role: 'run', page: null, clause: null, detail: {} },
      { seq: 3, ts: '2026-12-27T15:26:25Z', stage: 'run', kind: 'run_failed', status: 'failed', message: 'AI readers returned empty content', role: 'run', page: null, clause: null, detail: {} },
    ];
    const s = reduce(initialState(), failedEvents);
    const agents = buildAgentRecords(s, failedEvents);
    expect(agents.find((a) => a.slot === 'ingest')?.status).toBe('failed');
    expect(agents.find((a) => a.slot === 'a1')?.status).toBe('skipped');
    expect(agents.find((a) => a.slot === 'a1')?.reason).toMatch(/Did not run — the check stopped earlier/);

    render(
      <MotionConfig reducedMotion="user">
        <LiveMap state={s} events={failedEvents} picked={null} onPick={() => {}} />
      </MotionConfig>,
    );
    expect(screen.queryByText('Not run yet')).toBeNull();
    expect(screen.getAllByText(/Did not run — the check stopped earlier/).length).toBeGreaterThanOrEqual(5);
  });

  it('shows measured read 5/5 from studio pages API and navigates pages with OCR check details', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith('/pages')) {
          return new Response(
            JSON.stringify({
              ready: true,
              done: 5,
              total: 5,
              rows: [
                { page: 1, width_pt: 595, height_pt: 842, bucket: 'TEXT_ONLY', reason: 'trustworthy native text', signals: { char_count: 2068, text_coverage: 0.35, image_count: 0, image_coverage: 0, garble_ratio: 0, alnum_ratio: 0.96, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [], fragments: 30, clauses: 8, min_confidence: 1.0, reviewed: false },
                { page: 2, width_pt: 595, height_pt: 842, bucket: 'TEXT_ONLY', reason: 'trustworthy native text', signals: { char_count: 1807, text_coverage: 0.34, image_count: 0, image_coverage: 0, garble_ratio: 0, alnum_ratio: 0.97, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [], fragments: 25, clauses: 9, min_confidence: 1.0, reviewed: false },
                { page: 3, width_pt: 595, height_pt: 842, bucket: 'TEXT_ONLY', reason: 'trustworthy native text', signals: { char_count: 1221, text_coverage: 0.25, image_count: 0, image_coverage: 0, garble_ratio: 0, alnum_ratio: 0.96, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [], fragments: 15, clauses: 5, min_confidence: 1.0, reviewed: false },
                { page: 4, width_pt: 595, height_pt: 842, bucket: 'OCR_NEEDED', reason: 'image-only page', signals: { char_count: 0, text_coverage: 0, image_count: 1, image_coverage: 0.9, garble_ratio: 0, alnum_ratio: 0, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [[10, 10, 500, 700]], fragments: 22, clauses: 1, min_confidence: 0.976, reviewed: false },
                { page: 5, width_pt: 595, height_pt: 842, bucket: 'OCR_NEEDED', reason: 'image-only page', signals: { char_count: 0, text_coverage: 0, image_count: 1, image_coverage: 0.9, garble_ratio: 0, alnum_ratio: 0, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [[10, 10, 500, 700]], fragments: 18, clauses: 1, min_confidence: 0.948, reviewed: false },
              ],
            }),
            { status: 200, headers: { 'content-type': 'application/json' } },
          );
        }
        if (url.endsWith('/pages/4')) {
          return new Response(
            JSON.stringify({
              page: 4, width_pt: 595, height_pt: 842, bucket: 'OCR_NEEDED', reason: 'image-only page',
              signals: { char_count: 0, text_coverage: 0, image_count: 1, image_coverage: 0.9, garble_ratio: 0, alnum_ratio: 0, thin_vector_count: 0, native_table_count: 0, rotation: 0 },
              ocr_regions: [[10, 10, 500, 700]], fragments: 22, clauses: 1, min_confidence: 0.976, reviewed: false,
              fragment_list: [], clause_spans: [], thresholds: [],
              ocr_checks: [{ region_index: 0, mean_confidence: 0.9912, gate_passed: true, gate_failures: [], fell_back: false, quality_warnings: [], selection_reason: 'primary_passed' }],
            }),
            { status: 200, headers: { 'content-type': 'application/json' } },
          );
        }
        return new Response(JSON.stringify({ page: 1, width_pt: 595, height_pt: 842, bucket: 'TEXT_ONLY', reason: 'trustworthy native text', signals: { char_count: 2068, text_coverage: 0.35, image_count: 0, image_coverage: 0, garble_ratio: 0, alnum_ratio: 0.96, thin_vector_count: 0, native_table_count: 0, rotation: 0 }, ocr_regions: [], fragments: 30, clauses: 8, min_confidence: 1.0, reviewed: false, fragment_list: [{ id: 'f-1', page: 1, text: 'Banks shall extend collateral-free loans up to Rs. 25 lakh.', bbox: [0, 0, 100, 20], source: 'native', confidence: 1.0, clause_id: 'c-1' }], clause_spans: [], thresholds: [], ocr_checks: [] }), { status: 200, headers: { 'content-type': 'application/json' } });
      }),
    );

    const events: UiEvent[] = [
      { seq: 1, ts: '2026-12-27T15:30:00Z', stage: 'run', kind: 'run_done', status: 'done', message: 'Done', role: 'run', page: null, clause: null, detail: {} },
    ];
    const s = reduce(initialState(), events);
    const ingestAgent = makeAgent({ slot: 'ingest', role: 'Source · Document', status: 'completed', eventCount: 1 });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <MotionConfig reducedMotion="user">
            <LiveWorkbench
              agent={ingestAgent}
              runningAgents={[]}
              following
              runId="r-test"
              run={undefined}
              state={s}
              events={events}
              now={Date.now()}
              onSelectSlot={() => {}}
              onFollowLive={() => {}}
              onOpenLogs={() => {}}
            />
          </MotionConfig>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('read 5/5')).toBeInTheDocument();
    expect(screen.getByText('Page 1 / 5')).toBeInTheDocument();
    expect(screen.getByText(/char_count=2068/)).toBeInTheDocument();
    expect(screen.getByText(/Native text · gate passed/)).toBeInTheDocument();
    expect(await screen.findByText(/Banks shall extend collateral-free loans/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Select page 4' }));
    expect(await screen.findByText('Page 4 / 5')).toBeInTheDocument();
    expect(screen.getByText(/route=scanned/)).toBeInTheDocument();
    expect(await screen.findByText(/Primary OCR \(primary_passed\)/)).toBeInTheDocument();
    expect(screen.getByText(/Gate:/)).toBeInTheDocument();
    expect(screen.getByText(/Passed/)).toBeInTheDocument();
  });

  it('RunHeader shows "not verified" instead of green "chain ok" when auditVerified is null', () => {
    render(
      <MemoryRouter>
        <RunHeader runId="r-fail" run={undefined} auditEvents={0} auditVerified={null} mode="review" />
      </MemoryRouter>,
    );
    expect(screen.getByText(/0 events · not verified/)).toBeInTheDocument();
    expect(screen.queryByText(/chain ok/i)).toBeNull();
  });
});
