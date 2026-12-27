import * as RTooltip from '@radix-ui/react-tooltip';
import { fireEvent, render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import type { ReactNode } from 'react';
import {
  EvidenceCard,
  HoldButton,
  NOT_REPORTED,
  StageTrack,
  ThreeWayCompare,
  type ComparisonStatus,
} from '@/ui/kit';

function wrap(ui: ReactNode) {
  return render(
    <MotionConfig reducedMotion="always">
      <RTooltip.Provider>{ui}</RTooltip.Provider>
    </MotionConfig>,
  );
}

describe('VINCARA OS kit extensions (C1)', () => {
  it('HoldButton never confirms on a single click', () => {
    const onConfirm = vi.fn();
    wrap(<HoldButton onConfirm={onConfirm}>Roll back</HoldButton>);
    const btn = screen.getByRole('button', { name: /Roll back/i });
    fireEvent.click(btn);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('StageTrack renders one connected track with animated indicator and blocked tooltip', () => {
    const onSelect = vi.fn();
    const { container } = wrap(
      <StageTrack
        currentStage={25}
        onSelectStage={onSelect}
        stages={[
          { stage: 5, userCount: 1 },
          { stage: 25, userCount: 2 },
          { stage: 50, userCount: 3, blockedBy: 'open_critical_issue: ISS-0007' },
          { stage: 100, userCount: 5, blockedBy: 'window_incomplete' },
        ]}
      />,
    );
    expect(container.querySelector('[data-stage-indicator="true"]')).not.toBeNull();
    const blocked = screen.getByRole('button', { name: /Stage 50 percent.*blocked by open_critical_issue: ISS-0007/i });
    expect(blocked).toBeDisabled();
    fireEvent.click(blocked);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('EvidenceCard shows quote, source line, and expand control for long quotes', () => {
    const longQuote = 'Banks shall extend collateral-free loans up to Rs. 25 lakh to all MSE units. '.repeat(4);
    wrap(
      <EvidenceCard
        obligationId="OBL-0117"
        title="Collateral-free loans"
        quote={longQuote}
        sourceRef="RBI/2026-27/118"
        page={4}
        charStart={1203}
        charEnd={1450}
      />,
    );
    expect(screen.getByText(/RBI\/2026-27\/118/)).toBeInTheDocument();
    expect(screen.getByText(/Expand full quote/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Expand full quote/ }));
    expect(screen.getByText(/Collapse quote/)).toBeInTheDocument();
  });

  it.each<ComparisonStatus>([
    'not_compared_missing_circular',
    'not_compared_missing_policy',
    'not_compared_missing_rule',
    'not_compared_missing_both',
    'skipped',
  ])('ThreeWayCompare NEVER shows aligned or failed for %s', (status) => {
    wrap(
      <ThreeWayCompare
        circularValue={null}
        policyValue={null}
        ruleValue={null}
        circularVsPolicyStatus={status}
        policyVsRuleStatus={status}
      />,
    );
    expect(screen.queryByText(/^aligned$/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^failed$/i)).not.toBeInTheDocument();
    expect(screen.getAllByText(/not compared/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(NOT_REPORTED).length).toBeGreaterThanOrEqual(3);
  });

  it('ThreeWayCompare never says aligned when it was not told the differences', () => {
    const { container } = wrap(
      <ThreeWayCompare
        circularValue="up to 20 lakh"
        policyValue="threshold: up to 10 lakh"
        ruleValue={null}
        circularVsPolicyStatus="compared"
        policyVsRuleStatus="compared"
      />,
    );
    expect(screen.queryByText(/^aligned$/i)).not.toBeInTheDocument();
    expect(container.querySelector('[data-gutter="circular-policy"]')).toHaveTextContent('not compared');
  });

  it('ThreeWayCompare names the field that differs', () => {
    const { container } = wrap(
      <ThreeWayCompare
        circularValue="up to 20 lakh"
        policyValue="threshold: up to 10 lakh"
        ruleValue={null}
        circularVsPolicyStatus="compared"
        circularVsPolicyDiffers
        circularVsPolicyFields={['threshold']}
        policyVsRuleStatus="not_compared_missing_rule"
      />,
    );
    expect(container.querySelector('[data-gutter="circular-policy"]')).toHaveTextContent('differs in threshold');
  });

  it('ThreeWayCompare draws drift line when policy vs rule differs', () => {
    const { container } = wrap(
      <ThreeWayCompare
        circularValue="₹25 lakh"
        policyValue="₹25 lakh"
        ruleValue="₹5 lakh"
        circularVsPolicyStatus="compared"
        policyVsRuleStatus="compared"
        policyVsRuleDiffers
      />,
    );
    const driftGutter = container.querySelector('[data-gutter="policy-rule"]');
    expect(driftGutter?.getAttribute('data-drift')).toBe('true');
    expect(driftGutter?.querySelector('svg line')).not.toBeNull();
    expect(screen.getByText('differs')).toBeInTheDocument();
  });
});
