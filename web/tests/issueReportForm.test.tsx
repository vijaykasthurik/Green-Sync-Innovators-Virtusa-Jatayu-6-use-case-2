import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { IssueReportForm } from '@/scenes/issues';

describe('IssueReportForm (E2)', () => {
  it('prefills read-only rule, version and stage and lists severity explanations', () => {
    render(
      <IssueReportForm
        userId="user-3"
        userName="Fatima Sheikh"
        ruleId="RULE-MSE-COLLATERAL-01"
        ruleVersion={4}
        stage={25}
      />,
    );
    expect(screen.getByText('RULE-MSE-COLLATERAL-01')).toBeInTheDocument();
    expect(screen.getByText('v4')).toBeInTheDocument();
    expect(screen.getByText('25%')).toBeInTheDocument();
    expect(screen.getByText('Confusing, but the decision is correct')).toBeInTheDocument();
    expect(screen.getByText('The decision is wrong and money or compliance is at risk')).toBeInTheDocument();
  });

  it('shows persistent issue id on success', async () => {
    const submitFn = vi.fn().mockResolvedValue({ issue_id: 'ISS-0042', status: 'open' });
    render(
      <IssueReportForm
        userId="user-3"
        ruleId="RULE-MSE-COLLATERAL-01"
        ruleVersion={4}
        stage={25}
        submitFn={submitFn}
      />,
    );
    fireEvent.change(screen.getByLabelText(/what happened/i), {
      target: { value: 'Collateral demanded below 25L' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Submit issue' }));
    await waitFor(() => {
      expect(screen.getByText('Reference ISS-0042')).toBeInTheDocument();
    });
    expect(submitFn).toHaveBeenCalledTimes(1);
  });

  it('completes press-and-hold via keyboard Space when critical severity is selected', async () => {
    let now = 1000;
    const nowSpy = vi.spyOn(performance, 'now').mockImplementation(() => now);
    const rafSpy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      now += 800;
      cb(now);
      return 1;
    });

    try {
      const submitFn = vi.fn().mockResolvedValue({ issue_id: 'ISS-0099', status: 'open' });
      render(
        <IssueReportForm
          userId="user-3"
          ruleId="RULE-MSE-COLLATERAL-01"
          ruleVersion={4}
          stage={25}
          submitFn={submitFn}
        />,
      );
      fireEvent.change(screen.getByLabelText(/what happened/i), {
        target: { value: 'Critical compliance risk' },
      });
      fireEvent.click(screen.getByRole('radio', { name: /critical/i }));
      const holdBtn = screen.getByRole('button', { name: 'Hold to submit critical issue report' });
      fireEvent.keyDown(holdBtn, { key: ' ' });
      await waitFor(() => {
        expect(screen.getByText('Reference ISS-0099')).toBeInTheDocument();
      });
      expect(submitFn).toHaveBeenCalledWith(
        expect.objectContaining({ severity: 'critical', description: 'Critical compliance risk' }),
      );
    } finally {
      rafSpy.mockRestore();
      nowSpy.mockRestore();
    }
  });

  it('renders the API failure reason verbatim', async () => {
    const submitFn = vi.fn().mockRejectedValue(new Error('Rate limit exceeded for borrower'));
    render(
      <IssueReportForm
        userId="user-3"
        ruleId="RULE-MSE-COLLATERAL-01"
        ruleVersion={4}
        stage={25}
        submitFn={submitFn}
      />,
    );
    fireEvent.change(screen.getByLabelText(/what happened/i), {
      target: { value: 'Threshold mismatch' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Submit issue' }));
    await waitFor(() => {
      expect(screen.getByText('Rate limit exceeded for borrower')).toBeInTheDocument();
    });
  });
});
