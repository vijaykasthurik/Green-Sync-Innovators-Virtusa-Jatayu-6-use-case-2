import { render, act } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import type { UiEvent } from '@/api/types';
import { SingleLineTicker } from '@/scenes/LiveWorkbench';

function makeEvent(seq: number): UiEvent {
  return {
    seq,
    ts: `2026-12-22T06:00:00.${String(seq).padStart(3, '0')}Z`,
    stage: 'read',
    role: 'ingest',
    kind: 'page_done',
    status: 'ok',
    message: `burst-msg-${seq}`,
    clause: null,
    page: 1,
    detail: {},
  };
}

describe('SingleLineTicker burst behaviour', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('queues 30 burst events, shows 1 line at a time in order, each >= 350ms', () => {
    const initial = [makeEvent(1)];
    const { container, rerender } = render(<SingleLineTicker events={initial} frozen={false} onViewLogs={() => {}} />);

    const getTitle = () => container.querySelector('[data-workbench-ticker] [title]')?.getAttribute('title') ?? '';
    expect(getTitle()).toContain('burst-msg-1');

    const seen: { msg: string; t: number }[] = [{ msg: 'burst-msg-1', t: Date.now() }];
    const record = () => {
      const m = getTitle().match(/burst-msg-\d+/)?.[0];
      if (m && seen[seen.length - 1]?.msg !== m) {
        seen.push({ msg: m, t: Date.now() });
      }
    };

    // Feed 29 more events within ~870ms (30 total in < 1s)
    const all: UiEvent[] = [...initial];
    for (let i = 2; i <= 30; i++) {
      all.push(makeEvent(i));
      act(() => {
        vi.advanceTimersByTime(30);
        rerender(<SingleLineTicker events={[...all]} frozen={false} onViewLogs={() => {}} />);
      });
      record();
    }

    // Advance in 350ms steps until queue drains
    for (let step = 0; step < 35; step++) {
      act(() => {
        vi.advanceTimersByTime(350);
      });
      record();
    }

    expect(seen.map((s) => s.msg)).toEqual(Array.from({ length: 30 }, (_, i) => `burst-msg-${i + 1}`));
    for (let i = 1; i < seen.length; i++) {
      const cur = seen[i];
      const prev = seen[i - 1];
      if (cur && prev) {
        expect(cur.t - prev.t).toBeGreaterThanOrEqual(350);
      }
    }
  });
});
