import { expect, test } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';

/** Leaving a page at the moment its own code arrives once left the screen blank for good. */
test('Going back while a page is still arriving never leaves a blank screen', async ({ page }) => {
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/signin/);

  let release: (() => void) | null = null;
  await page.route(/assets\/NewAnalysis.*\.js/, async (route) => {
    await new Promise<void>((done) => (release = done));
    await route.continue();
  });
  const home = page.getByRole('heading', { name: /rbi_msme_amendment_2026/ });
  for (const after of [0, 20, 40]) {
    release = null;
    await page.goto('/');
    await expect(home).toBeVisible();
    await page.getByRole('button', { name: 'New analysis' }).click();
    await expect.poll(() => release !== null).toBe(true);
    await page.waitForTimeout(150);
    await page.evaluate(() => window.history.back());
    await page.waitForTimeout(after);
    (release as (() => void) | null)?.();
    await expect(page).toHaveURL(/\/$/);
    await expect(home).toBeVisible();
  }
});
