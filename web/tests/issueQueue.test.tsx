import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { IssueQueue, type IssueRecord } from '@/components/IssueQueue';

const ISSUES: IssueRecord[] = [
  {
    issue_id: 'ISS-0001',
    user_id: 'user-2',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    rule_version: 4,
    stage: 25,
    severity: 'low',
    description: 'Label wording confusing',
    status: 'open',
    reported_at: new Date().toISOString(),
  },
  {
    issue_id: 'ISS-0002',
    user_id: 'user-3',
    rule_id: 'RULE-MSE-COLLATERAL-01',
    rule_version: 4,
    stage: 25,
    severity: 'critical',
    description: 'Collateral demanded below 25L',
    status: 'open',
    reported_at: new Date().toISOString(),
  },
];

describe('IssueQueue (E4)', () => {
  it('pins critical issues to top and arms rollback without calling it automatically', () => {
    const onAction = vi.fn();
    render(<IssueQueue issues={ISSUES} onAction={onAction} />);
    const section = screen.getByLabelText('Admin issue queue');
    expect(section).toHaveAttribute('data-rollback-armed', 'true');
    const items = screen.getAllByRole('listitem');
    expect(items[0]).toHaveAttribute('data-issue-row', 'ISS-0002');
    expect(onAction).not.toHaveBeenCalled();
  });

  it('refuses to submit Acknowledge without a non-empty reason', async () => {
    const onAction = vi.fn().mockResolvedValue(undefined);
    render(<IssueQueue issues={ISSUES} onAction={onAction} />);
    const [firstAck] = screen.getAllByRole('button', { name: 'Acknowledge' });
    expect(firstAck).toBeDefined();
    if (firstAck) fireEvent.click(firstAck);
    await waitFor(() => {
      expect(screen.getByText('Enter a reason before submitting this action.')).toBeInTheDocument();
    });
    expect(onAction).not.toHaveBeenCalled();
  });

  it('calls onAction with typed reason when Acknowledge is clicked', async () => {
    const onAction = vi.fn().mockResolvedValue(undefined);
    render(<IssueQueue issues={ISSUES} onAction={onAction} />);
    fireEvent.change(screen.getByLabelText('Action reason for ISS-0002'), {
      target: { value: 'Confirmed with loan officer' },
    });
    const [firstAck] = screen.getAllByRole('button', { name: 'Acknowledge' });
    expect(firstAck).toBeDefined();
    if (firstAck) fireEvent.click(firstAck);
    await waitFor(() => {
      expect(onAction).toHaveBeenCalledWith('ISS-0002', 'acknowledge', 'Confirmed with loan officer');
    });
  });

  it('completes press-and-hold on Roll back and renders API refusal reason', async () => {
    let now = 1000;
    const nowSpy = vi.spyOn(performance, 'now').mockImplementation(() => now);
    const rafSpy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      now += 800;
      cb(now);
      return 1;
    });

    try {
      const onAction = vi.fn().mockRejectedValue(new Error('Rollback blocked: missing actor role'));
      render(<IssueQueue issues={ISSUES} onAction={onAction} />);
      fireEvent.change(screen.getByLabelText('Action reason for ISS-0002'), {
        target: { value: 'Rolling back due to collateral error' },
      });
      const holdBtn = screen.getByRole('button', { name: 'Hold to roll back rule for ISS-0002' });
      fireEvent.keyDown(holdBtn, { key: ' ' });
      await waitFor(() => {
        expect(onAction).toHaveBeenCalledWith(
          'ISS-0002',
          'roll_back',
          'Rolling back due to collateral error',
        );
      });
      await waitFor(() => {
        expect(screen.getByText('Rollback blocked: missing actor role')).toBeInTheDocument();
      });
    } finally {
      rafSpy.mockRestore();
      nowSpy.mockRestore();
    }
  });
});
