import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';

async function signInHere(page: Page, who: string) {
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

const REFUSED = {
  '/admin': 'This area is for admins',
  '/new': 'This area is for analysts, approvers and admins',
};

for (const [who, openTo] of Object.entries({
  viewer: [],
  compliance: [],
  risk: [],
  it: [],
  analyst: ['/new'],
  approver: ['/new'],
  admin: ['/new', '/admin'],
} as Record<string, string[]>)) {
  test(`${who} is told plainly which pages are not theirs`, async ({ page }) => {
    // The deep link survives sign-in, whether or not the page turns out to be theirs.
    await page.goto('/admin');
    await expect(page).toHaveURL(/\/signin$/);
    await signInHere(page, who);
    for (const [path, title] of Object.entries(REFUSED)) {
      if (path !== '/admin') await page.goto(path);
      // An admin asking for /admin is sent on to the dashboard; anyone else is refused where they are.
      await expect(page).toHaveURL(new RegExp(who === 'admin' && path === '/admin' ? '/dashboard$' : `${path}$`));
      const refusal = page.getByRole('heading', { name: title });
      if (openTo.includes(path)) {
        await expect(page.locator('main h1, main input[type=file]').first()).toBeAttached();
        await expect(refusal).toHaveCount(0);
      } else {
        await expect(refusal).toBeVisible();
        await expect(page.getByRole('button', { name: 'Account menu' })).toBeVisible();
        await expect(page.getByRole('button', { name: /roll back/i })).toHaveCount(0);
      }
    }
  });
}

test('the API still refuses an analyst who rolls back without the screen', async ({ page }) => {
  await page.goto('/signin');
  await signInHere(page, 'analyst');
  await expect(page).toHaveURL(/\/$/);
  const { csrf } = await (await page.request.get('/api/auth/session')).json();
  const r = await page.request.post('/api/rollout/RULE-MSE-COLLATERAL-01/rollback', {
    headers: { 'X-CSRF-Token': csrf },
    data: { reason: 'should be refused' },
  });
  expect(r.status()).toBe(403);
  expect((await r.json()).code).toBe('not_authorised');
});

test('a refused person can change account and land on the page they wanted', async ({ page }, info) => {
  await page.goto('/signin');
  await signInHere(page, 'viewer');
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/admin');
  await expect(page.getByRole('heading', { name: REFUSED['/admin'] })).toBeVisible();
  await page.waitForTimeout(700); // the scene transition fades text, which axe reads as low contrast
  const { violations } = await new AxeBuilder({ page }).include('main').analyze();
  expect(violations.map((v) => v.id)).toEqual([]);
  await page.screenshot({ path: info.outputPath('refusal.png') });
  await page.getByRole('button', { name: 'Sign in as someone else' }).click();
  await expect(page).toHaveURL(/\/signin$/);
  await signInHere(page, 'admin');
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole('heading', { name: 'Rollout, monitors & governance' })).toBeVisible();
});
