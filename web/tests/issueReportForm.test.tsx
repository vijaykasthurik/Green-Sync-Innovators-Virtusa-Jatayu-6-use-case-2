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

  it('switches to press-and-hold when critical severity is selected', () => {
    render(
      <IssueReportForm
        userId="user-3"
        ruleId="RULE-MSE-COLLATERAL-01"
        ruleVersion={4}
        stage={25}
      />,
    );
    fireEvent.click(screen.getByRole('radio', { name: /critical/i }));
    expect(screen.getByRole('button', { name: 'Hold to submit critical issue report' })).toBeInTheDocument();
  });
});
