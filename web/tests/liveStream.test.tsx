import { act, render, renderHook, screen } from '@testing-library/react';
import { StrictMode } from 'react';
import { useRunEvents } from '@/api/useRunEvents';
import { LiveLog } from '@/scenes/LiveLog';
import type { UiEvent } from '@/api/types';
import fixture from './fixtures/scanned-events.json';

const all = (Array.isArray(fixture) ? fixture : (fixture as unknown as { events: UiEvent[] }).events) as UiEvent[];

class FakeSource {
  static last: FakeSource;
  handlers: Record<string, ((m?: unknown) => void)[]> = {};
  constructor() {
    FakeSource.last = this;
  }
  addEventListener(k: string, f: (m?: unknown) => void) {
    (this.handlers[k] ??= []).push(f);
  }
  close() {}
  emit(k: string, data?: UiEvent) {
    this.handlers[k]?.forEach((f) => f(data ? { data: JSON.stringify(data) } : undefined));
  }
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('EventSource', FakeSource);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('delivers each event while the run is still going, and counts the pages', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('[]')));
  const hook = renderHook(() => useRunEvents('r1'), { wrapper: StrictMode });
  const seen: number[] = [];
  const pages: number[] = [];
  const current: (number | null)[] = [];
  for (const e of all.slice(0, 20)) {
    await act(async () => {
      FakeSource.last.emit('ui', e);
      await vi.advanceTimersByTimeAsync(150);
    });
    seen.push(hook.result.current.events.length);
    pages.push(hook.result.current.state.pagesRead);
    current.push(hook.result.current.state.currentPage);
  }
  expect(seen).toEqual(Array.from({ length: 20 }, (_, i) => i + 1));
  expect(Math.max(...pages)).toBe(2);
  expect(current).toContain(2);
  expect(hook.result.current.ended).toBe(false);
});

it('reads the stored events when the stream says nothing, and says so', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(all.slice(0, 8)))));
  const hook = renderHook(() => useRunEvents('r1'));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(6500);
  });
  expect(hook.result.current.events.length).toBe(8);
  expect(hook.result.current.notes.map((n) => n.text)).toEqual(['The live stream is not delivering. Reading the stored events instead.']);
});

it('says when the connection drops and keeps what it has', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('[]')));
  const hook = renderHook(() => useRunEvents('r1'));
  await act(async () => {
    FakeSource.last.emit('ui', all[0]);
    await vi.advanceTimersByTimeAsync(150);
    FakeSource.last.emit('error');
  });
  render(<LiveLog events={hook.result.current.events} notes={hook.result.current.notes} running />);
  expect(screen.getByText(/connection dropped/i)).toBeInTheDocument();
  expect(screen.getByText((all[0] as UiEvent).message)).toBeInTheDocument();
});
