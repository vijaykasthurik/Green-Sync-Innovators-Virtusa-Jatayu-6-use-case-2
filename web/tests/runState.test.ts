import digital from './fixtures/digital-events.json';
import scanned from './fixtures/scanned-events.json';
import type { UiEvent } from '@/api/types';
import { currentStage, initialState, reduce, STAGES } from '@/lib/runState';

const D = digital as UiEvent[];
const S = scanned as UiEvent[];

describe('live run reducer on REAL recorded backend streams', () => {
  it('ends with every stage done and the run complete (digital)', () => {
    const s = reduce(initialState(), D);
    expect(s.phase.status).toBe('done');
    for (const k of STAGES) expect(s.stages[k].status).toBe('done');
    expect(s.totalPages).toBe(2);
    expect(s.pagesRead).toBe(2);
    expect(s.pages.every((p) => p.kind === 'digital')).toBe(true);
    expect(s.firstCount).toBe(3);
    expect(s.secondCount).toBe(5);
    expect(s.readersAgree).toBe(false);
    expect(s.agreed).toBe(0);
  });

  it('shows scanned pages read with OCR, with real confidence (scanned)', () => {
    const s = reduce(initialState(), S);
    expect(s.pages.map((p) => p.kind)).toEqual(['scanned', 'scanned']);
    expect(s.pages.every((p) => p.ocr === 'done')).toBe(true);
    expect(s.scannedDone).toBe(2);
    expect(s.pages[0]?.confidence).toBeGreaterThan(0.9);
    expect(s.coverage).toEqual({ flagged: 1, done: true });
  });

  it('second opinion: each disputed item gets Advocate → Challenger → Judge in order', () => {
    const s = reduce(initialState(), D);
    expect(s.debates).toHaveLength(6);
    for (const d of s.debates) {
      expect([d.advocate, d.challenger, d.judge]).toEqual(['done', 'done', 'done']);
      expect(d.ruling).toMatch(/applies|cannot_determine|does_not_apply/);
    }
    // Mid-debate: after the advocate event for item 1, the challenger is the one working.
    const idx = D.findIndex((e) => e.kind === 'advocate_done');
    const mid = reduce(initialState(), D.slice(0, idx + 1));
    expect(mid.debates[0]?.advocate).toBe('done');
    expect(mid.debates[0]?.challenger).toBe('working');
    expect(mid.debates[0]?.judge).toBe('waiting');
  });

  it('comparisons: "not checked" is never counted as "no differences"', () => {
    const s = reduce(initialState(), D);
    expect(s.pairs.circular_policy.compared).toBe(0);
    expect(s.pairs.circular_policy.notCompared).toBeGreaterThan(0);
    expect(s.pairs.circular_policy.reasons[0]).toContain('no bank policy');
    expect(s.pairs.circular_rule.differences).toBeGreaterThan(0);
  });

  it('replaying in chunks gives exactly the same state as one batch (refresh/resume safe)', () => {
    const whole = reduce(initialState(), D);
    let chunked = initialState();
    for (let i = 0; i < D.length; i += 7) chunked = reduce(chunked, D.slice(i, i + 7));
    expect(chunked).toEqual(whole);
    // duplicates (e.g. after a reconnect) are ignored
    expect(reduce(whole, D)).toBe(whole);
  });

  it('a failed run stays failed and marks the active stage failed', () => {
    const cut = D.findIndex((e) => e.kind === 'first_reader_done');
    const evs = D.slice(0, cut);
    const last = evs[evs.length - 1] as UiEvent;
    const failed: UiEvent = { ...last, seq: last.seq + 1, stage: 'run', kind: 'run_failed', status: 'failed', message: 'The AI service could not be reached.', detail: {} };
    const s = reduce(initialState(), [...evs, failed]);
    expect(s.phase.status).toBe('failed');
    expect(s.stages.find.status).toBe('failed');
    expect(s.stages.find.reason).toBe('The AI service could not be reached.');
    expect(s.stages.check.status).toBe('skipped');
    expect(s.stages.check.reason).toMatch(/^Did not run — the check stopped earlier/);
    expect(currentStage(s)).toBe('find');
  });

  it('no percentage/ETA is invented: page counter uses real counts only', () => {
    const firstRead = D.findIndex((e) => e.kind === 'page_read');
    const s = reduce(initialState(), D.slice(0, firstRead + 1));
    expect(s.pagesRead).toBe(1);
    expect(s.totalPages).toBe(2);
  });

  it('increments pagesRead on routed digital and ocr_failed pages and marks waiting stages skipped on halt', () => {
    const evs = [
      { seq: 1, ts: '2026-12-27T00:00:00Z', stage: 'read', kind: 'pages_total', status: 'progress', message: '2 pages', role: 'reader', page: null, clause: null, detail: { pages: 2 } },
      { seq: 2, ts: '2026-12-27T00:00:01Z', stage: 'read', kind: 'page_routed', status: 'progress', message: 'Page 1: digital', role: 'reader', page: 1, clause: null, detail: { route: 'digital' } },
      { seq: 3, ts: '2026-12-27T00:00:02Z', stage: 'read', kind: 'page_ocr_failed', status: 'failed', message: 'Page 2 OCR failed', role: 'reader', page: 2, clause: null, detail: { reason: 'junk_ratio 0.42 > 0.25' } },
      { seq: 4, ts: '2026-12-27T00:00:03Z', stage: 'readers', kind: 'run_halted', status: 'failed', message: 'Halted at Layer 3', role: 'readers', page: null, clause: null, detail: {} },
    ] as Parameters<typeof reduce>[1];
    const s = reduce(initialState(), evs);
    expect(s.pagesRead).toBe(2);
    expect(s.failedPages).toEqual([{ page: 2, reason: 'junk_ratio 0.42 > 0.25' }]);
    expect(s.stages.compare.status).toBe('skipped');
    expect(s.stages.changes.status).toBe('skipped');
  });
});
