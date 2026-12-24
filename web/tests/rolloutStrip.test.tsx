import * as RTooltip from '@radix-ui/react-tooltip';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RolloutStrip } from '@/components/RolloutStrip';

function renderStrip(ui: React.ReactElement) {
  return render(<RTooltip.Provider>{ui}</RTooltip.Provider>);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RolloutStrip (E3)', () => {
  it('renders read-only stage track and never shows unknown monitor as green', () => {
    renderStrip(
      <RolloutStrip
        disableStream
        initialState={{
          ruleId: 'RULE-MSE-COLLATERAL-01',
          version: 4,
          stage: 25,
          userCount: 2,
          monitorName: 'Drift monitor',
          monitorState: 'unknown',
          rolledBackToVersion: 3,
        }}
      />,
    );
    expect(screen.getByText('RULE-MSE-COLLATERAL-01')).toBeInTheDocument();
    expect(screen.getByLabelText('Drift monitor: unknown')).toHaveAttribute('data-monitor-state', 'unknown');
    expect(screen.getByText(/Rolled back to/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss rollback notice' }));
    expect(screen.queryByText(/Rolled back to/i)).not.toBeInTheDocument();
  });

  it('renders nothing when initialState is null until an admin SSE event arrives', () => {
    const listeners: Record<string, Array<(ev: MessageEvent<string>) => void>> = {};
    const close = vi.fn();
    class MockEventSource {
      constructor(public url: string) {}
      addEventListener(type: string, cb: (ev: MessageEvent<string>) => void) {
        listeners[type] = [...(listeners[type] ?? []), cb];
      }
      close = close;
    }
    vi.stubGlobal('EventSource', MockEventSource);

    const { container, unmount } = renderStrip(<RolloutStrip initialState={null} />);
    expect(container.querySelector('[data-rollout-strip="true"]')).toBeNull();

    act(() => {
      for (const cb of listeners['admin'] ?? []) {
        cb(
          new MessageEvent('admin', {
            data: JSON.stringify({
              ruleId: 'RULE-MSE-COLLATERAL-01',
              version: 4,
              stage: 25,
              userCount: 2,
              monitorState: 'green',
            }),
          }),
        );
      }
    });

    expect(screen.getByText('RULE-MSE-COLLATERAL-01')).toBeInTheDocument();
    expect(screen.getByText('v4')).toBeInTheDocument();
    unmount();
    expect(close).toHaveBeenCalledTimes(1);
  });

  it('updates live from admin SSE events on /api/admin/events', () => {
    const listeners: Record<string, Array<(ev: MessageEvent<string>) => void>> = {};
    const close = vi.fn();
    class MockEventSource {
      constructor(public url: string) {}
      addEventListener(type: string, cb: (ev: MessageEvent<string>) => void) {
        listeners[type] = [...(listeners[type] ?? []), cb];
      }
      close = close;
    }
    vi.stubGlobal('EventSource', MockEventSource);

    const { unmount } = renderStrip(
      <RolloutStrip
        initialState={{
          ruleId: 'RULE-MSE-COLLATERAL-01',
          version: 4,
          stage: 5,
          userCount: 1,
          monitorName: 'Drift monitor',
          monitorState: 'unknown',
        }}
      />,
    );

    act(() => {
      for (const cb of listeners['admin'] ?? []) {
        cb(
          new MessageEvent('admin', {
            data: JSON.stringify({ stage: 25, userCount: 2, monitorState: 'green' }),
          }),
        );
      }
    });

    expect(screen.getByText('2 users')).toBeInTheDocument();
    expect(screen.getByLabelText('Drift monitor: green')).toHaveAttribute('data-monitor-state', 'green');
    unmount();
    expect(close).toHaveBeenCalledTimes(1);
  });
});
