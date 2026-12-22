import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const SCANNED = 'r-000000000000005c';

async function signIn(page: Page) {
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
}

async function checkAllEdgesAtCurrentZoom(page: Page) {
  const hits = page.locator('path[data-edge-hit="true"]');
  const count = await hits.count();
  expect(count).toBeGreaterThan(8);

  for (let i = 0; i < count; i++) {
    const pt = await hits.nth(i).evaluate((el) => {
      const p = el as SVGPathElement;
      const ctm = p.getScreenCTM();
      const container = el.closest('.rounded-panel');
      if (!ctm || !container) return null;
      const cr = container.getBoundingClientRect();
      const nodes = Array.from(container.querySelectorAll('[data-dag-node]')).map((n) => n.getBoundingClientRect());
      const len = p.getTotalLength();
      for (const frac of [0.5, 0.3, 0.7, 0.2, 0.8]) {
        const m = p.getPointAtLength(len * frac);
        const x = m.x * ctm.a + ctm.e;
        const y = m.y * ctm.d + ctm.f;
        const inBox = x >= cr.left + 8 && x <= cr.right - 8 && y >= cr.top + 48 && y <= cr.bottom - 48;
        const onNode = nodes.some((nr) => x >= nr.left - 2 && x <= nr.right + 2 && y >= nr.top - 2 && y <= nr.bottom + 2);
        if (inBox && !onNode) return { x, y };
      }
      return null;
    });
    if (!pt) continue;

    // Move mouse to the visible, unobstructed point on the edge path and wait >120ms for tooltip
    await page.mouse.move(pt.x, pt.y);
    await page.waitForTimeout(180);
    const tip = page.locator('[data-edge-tooltip="true"]');
    await expect(tip).toBeVisible({ timeout: 2000 });

    const check = await page.evaluate(() => {
      const t = document.querySelector('[data-edge-tooltip="true"]') as HTMLElement | null;
      if (!t) return null;
      const tr = t.getBoundingClientRect();
      const nodes = Array.from(document.querySelectorAll('[data-dag-node]')) as HTMLElement[];
      const overlaps: string[] = [];
      for (const n of nodes) {
        const nr = n.getBoundingClientRect();
        if (tr.left < nr.right - 0.5 && tr.right > nr.left + 0.5 && tr.top < nr.bottom - 0.5 && tr.bottom > nr.top + 0.5) {
          overlaps.push(n.getAttribute('data-dag-node') ?? 'node');
        }
      }
      const cx = tr.left + tr.width / 2;
      const cy = tr.top + tr.height / 2;
      const prevPe = t.style.pointerEvents;
      t.style.pointerEvents = 'auto';
      const topEl = document.elementFromPoint(cx, cy);
      t.style.pointerEvents = prevPe;
      const onTop = Boolean(topEl && (topEl === t || t.contains(topEl)));
      const line1 = t.querySelector('[data-edge-tooltip-line1="true"]')?.textContent?.trim() ?? '';
      return { overlaps, onTop, line1 };
    });

    expect(check).not.toBeNull();
    if (check) {
      expect(check.overlaps).toEqual([]);
      expect(check.onTop).toBe(true);
      expect(check.line1.length).toBeGreaterThan(0);
      expect(check.line1).not.toMatch(/[a-z]+_[a-z]+/);
    }
  }
}

for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
  test(`Edge hover tooltip sits on top layer with no node overlap at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await signIn(page);
    await page.goto(`/runs/${SCANNED}/live`);
    await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(300);

    await checkAllEdgesAtCurrentZoom(page);
  });
}

test('Edge hover tooltip stays clear at 70% and 100% zoom', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(300);

  const zoomIn = page.getByRole('button', { name: 'Zoom in' });
  // Step up to >= 70%
  await zoomIn.click();
  await page.waitForTimeout(150);
  await checkAllEdgesAtCurrentZoom(page);

  // Step up to ~100%
  await zoomIn.click();
  await zoomIn.click();
  await page.waitForTimeout(150);
  await checkAllEdgesAtCurrentZoom(page);
});
