import { describe, expect, it } from 'vitest';
import { PALETTE } from '@/theme/palette';

describe('palette measured contrast ratios (Section 2)', () => {
  it('defines all four base tokens and state colours with passing measured ratios', () => {
    expect(PALETTE.pine).toBe('#1F2E4A');
    expect(PALETTE.black).toBe('#343A40');
    expect(PALETTE.ivoryDark).toBe('#CED4DA');
    expect(PALETTE.ivoryLight).toBe('#F8F9FA');

    expect(PALETTE.compliant.fg).toBe('#1B6B45');
    expect(PALETTE.compliant.ratioOnLight).toBeGreaterThanOrEqual(4.5);
    expect(PALETTE.pending.fg).toBe('#8A5A05');
    expect(PALETTE.pending.ratioOnLight).toBeGreaterThanOrEqual(4.5);
    expect(PALETTE.action.fg).toBe('#A32D2D');
    expect(PALETTE.action.ratioOnLight).toBeGreaterThanOrEqual(4.5);
    expect(PALETTE.assessing.fg).toBe('#343A40');
    expect(PALETTE.assessing.ratioOnLight).toBeGreaterThanOrEqual(4.5);
  });

  it('defines distinct hues and measured ratios (>= 5:1 on light & >= 5:1 on navy) for all six agents', () => {
    const entries = Object.entries(PALETTE.agents);
    expect(entries).toHaveLength(6);
    const lightHexes = new Set(entries.map(([, a]) => a.light));
    const navyHexes = new Set(entries.map(([, a]) => a.navy));
    expect(lightHexes.size).toBe(6);
    expect(navyHexes.size).toBe(6);
    for (const [, a] of entries) {
      expect(a.lightRatio).toBeGreaterThanOrEqual(5);
      expect(a.navyRatio).toBeGreaterThanOrEqual(5);
    }
  });
});
