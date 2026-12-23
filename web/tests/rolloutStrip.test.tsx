import * as RTooltip from '@radix-ui/react-tooltip';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { RolloutStrip } from '@/components/RolloutStrip';

function renderStrip(ui: React.ReactElement) {
  return render(<RTooltip.Provider>{ui}</RTooltip.Provider>);
}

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
});
