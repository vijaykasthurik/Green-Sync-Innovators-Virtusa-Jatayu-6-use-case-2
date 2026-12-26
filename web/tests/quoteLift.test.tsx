import { render, screen } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import { QuoteLift } from '@/ui/QuoteLift';

describe('QuoteLift', () => {
  it('renders QuoteLift with verbatim quote and source line', () => {
    render(
      <MotionConfig reducedMotion="always">
        <QuoteLift quote="Collateral-free up to Rs. 25 lakh" sourceRef="RBI/2026-27/118 · p.4" lifted />
      </MotionConfig>,
    );
    expect(screen.getAllByText(/Collateral-free up to Rs\. 25 lakh/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/RBI\/2026-27\/118/)).toBeInTheDocument();
  });
});
