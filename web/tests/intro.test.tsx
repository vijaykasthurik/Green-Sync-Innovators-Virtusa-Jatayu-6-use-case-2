import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MotionConfig } from 'framer-motion';
import { IntroOverlay } from '@/scenes/IntroOverlay';
import { QuoteLift } from '@/ui/QuoteLift';

describe('IntroOverlay & QuoteLift (C2)', () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.pushState({}, '', '/');
  });

  it('renders QuoteLift with verbatim quote and source line', () => {
    render(
      <MotionConfig reducedMotion="always">
        <QuoteLift quote="Collateral-free up to Rs. 25 lakh" sourceRef="RBI/2026-27/118 · p.4" lifted />
      </MotionConfig>,
    );
    expect(screen.getAllByText(/Collateral-free up to Rs\. 25 lakh/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/RBI\/2026-27\/118/)).toBeInTheDocument();
  });

  it('skips via Skip button and remembers seen state', async () => {
    render(
      <MotionConfig reducedMotion="always">
        <IntroOverlay />
      </MotionConfig>,
    );
    expect(screen.getByRole('dialog', { name: /VINCARA OS introduction/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Skip|Enter workspace/i }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /VINCARA OS introduction/i })).not.toBeInTheDocument();
    });
    expect(window.localStorage.getItem('vincara_intro_seen_v1')).toBe('1');
  });

  it('skips via Escape key', async () => {
    render(
      <MotionConfig reducedMotion="always">
        <IntroOverlay />
      </MotionConfig>,
    );
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /VINCARA OS introduction/i })).not.toBeInTheDocument();
    });
  });

  it('does not crash when localStorage throws', async () => {
    const getSpy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    const setSpy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    try {
      render(
        <MotionConfig reducedMotion="always">
          <IntroOverlay />
        </MotionConfig>,
      );
      expect(screen.getByRole('dialog', { name: /VINCARA OS introduction/i })).toBeInTheDocument();
      fireEvent.keyDown(window, { key: 'Escape' });
      await waitFor(() => {
        expect(screen.queryByRole('dialog', { name: /VINCARA OS introduction/i })).not.toBeInTheDocument();
      });
    } finally {
      getSpy.mockRestore();
      setSpy.mockRestore();
    }
  });
});
