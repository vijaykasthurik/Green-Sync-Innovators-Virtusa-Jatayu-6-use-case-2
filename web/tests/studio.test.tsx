import * as RTooltip from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import digital from './fixtures/digital-events.json';
import scanned from './fixtures/scanned-events.json';
import type { UiEvent } from '@/api/types';
import { initialState, reduce } from '@/lib/runState';
import { NODES, nodeState, particlesFor } from '@/scenes/LivePipeline';
import { depthOf, parentOf } from '@/shell/Shell';
import { Background } from '@/shell/Background';
import { Donut, Histogram, RouteStrip, Sparkline, Trend } from '@/ui/charts';
import { Chip, Metric, NOT_REPORTED } from '@/ui/kit';

function wrap(ui: ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <MotionConfig reducedMotion="always">
          <RTooltip.Provider>{ui}</RTooltip.Provider>
        </MotionConfig>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const D = reduce(initialState(), digital as UiEvent[]);
const S = reduce(initialState(), scanned as UiEvent[]);

describe('navigation depth (zoom in / out)', () => {
  it('maps routes to scene depth and parent scene', () => {
    expect(depthOf('/')).toBe(0);
    expect(depthOf('/new')).toBe(1);
    expect(depthOf('/runs/r-1/live')).toBe(1);
    expect(depthOf('/runs/r-1')).toBe(1);
    expect(depthOf('/runs/r-1/pages/4')).toBe(2);
    expect(depthOf('/runs/r-1/obligations/F-001')).toBe(2);
    expect(parentOf('/runs/r-1/pages/4')).toBe('/runs/r-1');
    expect(parentOf('/runs/r-1')).toBe('/');
    expect(parentOf('/')).toBeNull();
  });
});

describe('live pipeline graph on REAL recorded streams', () => {
  it('every node settles done (or skipped with a reason) at the end of a real run', () => {
    for (const s of [D, S]) {
      for (const n of NODES) {
        const st = nodeState(n, s);
        expect(['done', 'skipped']).toContain(st.st);
        if (st.st === 'skipped') expect(st.reason).toBeTruthy();
      }
    }
  });

  it('mid-run: after the advocate event the advocate is done and the adjudicator is not yet active', () => {
    const evs = digital as UiEvent[];
    const i = evs.findIndex((e) => e.kind === 'advocate_done');
    const mid = reduce(initialState(), evs.slice(0, i + 1));
    const a3 = NODES.find((n) => n.k === 'a3');
    const a5 = NODES.find((n) => n.k === 'a5');
    expect(a3 && nodeState(a3, mid).st).toBe('done');
    expect(a5 && nodeState(a5, mid).st).not.toBe('active');
  });

  it('a failed run marks the active node failed', () => {
    const evs = digital as UiEvent[];
    const cut = evs.findIndex((e) => e.kind === 'first_reader_done');
    const last = evs[cut - 1] as UiEvent;
    const failed = reduce(initialState(), [...evs.slice(0, cut), { ...last, seq: last.seq + 1, stage: 'run', kind: 'run_failed', status: 'failed', message: 'stopped', detail: {} }]);
    const a1 = NODES.find((n) => n.k === 'a1');
    expect(a1 && nodeState(a1, failed).st).toBe('failed');
  });

  it('C3 reflects real event state: done, failed, skipped, or no result (never fake done)', () => {
    const c3 = NODES.find((n) => n.k === 'c3');
    expect(c3).toBeDefined();
    if (!c3) return;

    const doneSt = initialState();
    doneSt.analysisDone = true;
    doneSt.stages.readers = { ...doneSt.stages.readers, status: 'done' };
    expect(nodeState(c3, doneSt).st).toBe('done');

    const failSt = initialState();
    failSt.analysisDone = true;
    failSt.stages.readers = { ...failSt.stages.readers, status: 'failed', reason: 'halted' };
    expect(nodeState(c3, failSt)).toEqual({ st: 'failed', reason: 'halted' });

    const skipSt = initialState();
    skipSt.analysisDone = true;
    skipSt.stages.readers = { ...skipSt.stages.readers, status: 'skipped', reason: 'not needed' };
    expect(nodeState(c3, skipSt)).toEqual({ st: 'skipped', reason: 'not needed' });

    const missingEnd = initialState();
    missingEnd.analysisDone = true;
    missingEnd.stages.readers = { ...missingEnd.stages.readers, status: 'active' };
    expect(nodeState(c3, missingEnd)).toEqual({ st: 'idle', reason: 'no result' });
  });

  it('particles come only from real event kinds, routed by reader', () => {
    const q = (reader: string, found = true) => ({ seq: 1, ts: '', stage: 'find', kind: 'quote_checked', status: 'progress', message: '', detail: { reader, found } }) as UiEvent;
    expect(particlesFor(q('first'))).toEqual([{ from: 'a1', to: 'c3', tone: 'g' }]);
    expect(particlesFor(q('second'))).toEqual([{ from: 'a2', to: 'c3', tone: 'g' }]);
    expect(particlesFor(q('first', false))[0]?.tone).toBe('red');
    expect(particlesFor({ ...q('x'), kind: 'debate_requested' }).map((p) => p.to)).toEqual(['a3', 'a4']);
    expect(particlesFor({ ...q('x'), kind: 'page_read' })).toEqual([]);
  });
});

describe('not reported by backend', () => {
  it('a null metric says so instead of inventing a value', () => {
    wrap(<><Metric label="tokens" value={null} /><Metric label="calls" value={24} /></>);
    expect(screen.getByText(NOT_REPORTED)).toBeInTheDocument();
    expect(screen.getByText('calls')).toBeInTheDocument();
  });

  it('charts show an explicit state when there is no data', () => {
    wrap(
      <>
        <Histogram values={[]} />
        <Donut parts={[{ label: 'VERIFIED', value: 0, color: '#10B981' }]} />
        <Sparkline values={[6]} />
        <Trend points={[]} />
      </>,
    );
    expect(screen.getByText('no OCR fragments in this run')).toBeInTheDocument();
    expect(screen.getByText(NOT_REPORTED)).toBeInTheDocument();
    expect(screen.getByText('one run so far — no trend yet')).toBeInTheDocument();
    expect(screen.getByText('no completed runs')).toBeInTheDocument();
  });

  it('charts render real data', () => {
    wrap(
      <>
        <Histogram values={[0.95, 0.97, 0.99, 1]} />
        <RouteStrip routes={['digital', 'scanned', 'mixed']} />
        <Donut parts={[{ label: 'VERIFIED', value: 2, color: '#10B981' }, { label: 'DISPUTED', value: 4, color: '#F59E0B' }]} />
      </>,
    );
    expect(screen.getByRole('img', { name: /OCR confidence histogram of 4 fragments/ })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /Page \d/ })).toHaveLength(3);
    expect(screen.getByRole('img', { name: 'VERIFIED 2, DISPUTED 4' })).toBeInTheDocument();
  });
});

describe('status is never colour alone', () => {
  it('chips carry a word and an icon', () => {
    const { container } = wrap(<><Chip s="ok">VERIFIED</Chip><Chip s="idle" dashed>not_compared</Chip></>);
    expect(screen.getByText('VERIFIED')).toBeInTheDocument();
    expect(container.querySelectorAll('svg').length).toBe(2);
    expect(screen.getByText('not_compared').parentElement?.className).toContain('border-dashed');
  });
});

describe('3D fallback', () => {
  it('without WebGL (jsdom) the app uses the static mesh, never the canvas', () => {
    const { container } = render(<Background><div>scene</div></Background>);
    expect(container.querySelector('.mesh')).not.toBeNull();
    expect(container.querySelector('canvas')).toBeNull();
    expect(screen.getByText('scene')).toBeInTheDocument();
  });

  it('?webgl=0 forces the fallback', () => {
    window.history.pushState({}, '', '/?webgl=0');
    const { container } = render(<Background><div>scene</div></Background>);
    expect(container.querySelector('canvas')).toBeNull();
    window.history.pushState({}, '', '/');
  });

  it('reduced motion collapses animations globally and in framer-motion', async () => {
    const { readFileSync } = await import('node:fs');
    const css = readFileSync(`${process.cwd()}/src/styles.css`, 'utf8');
    expect(css).toMatch(/prefers-reduced-motion: reduce[\s\S]*animation-duration: 0\.001ms/);
    const main = readFileSync(`${process.cwd()}/src/main.tsx`, 'utf8');
    expect(main).toContain('<MotionConfig reducedMotion="user">');
  });
});
