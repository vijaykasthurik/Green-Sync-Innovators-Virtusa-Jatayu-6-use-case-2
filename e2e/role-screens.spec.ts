import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const ACCESS = JSON.parse(readFileSync(resolve(__dirname, '../web/src/auth/access.json'), 'utf8')) as Record<string, string[]>;
const RUN = '/runs/r-00000000000000d2';

const HOME: Record<string, string> = {
  viewer: 'Circular checks and rules',
  compliance: 'Compliance sign-off',
  risk: 'Risk sign-off',
  it: 'IT sign-off',
  approver: 'Changes waiting for review',
  admin: 'Rollout, monitors & governance',
};

/** The controls each action has on screen: the page to look at, and the name of the control. */
const CONTROLS: [action: string, path: string, name: RegExp][] = [
  ['start_run', '/', /^New analysis$/],
  ['report_issue', '/users', /report an issue/i],
  ['mark_page_reviewed', RUN, /mark page reviewed|page reviewed/i],
  ['mark_page_reviewed', `${RUN}/pages/1`, /mark reviewed|^reviewed$/i],
  ['decide_change', `${RUN}?tab=changes`, /^(accept|reject)$/i],
  ['move_rollout', '/dashboard', /^Stage \d+ percent/],
];
const READY: Record<string, RegExp> = {
  '/users': /accounts in cohort/,
  '/dashboard': /Active rollout stage/,
  [RUN]: /review status/,
  [`${RUN}/pages/1`]: /Text layer|OCR|Text/,
  [`${RUN}?tab=changes`]: /Before → After/,
};

async function signIn(page: Page, who: string) {
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/signin/);
}

for (const who of ['viewer', 'compliance', 'risk', 'it', 'analyst', 'approver', 'admin']) {
  test(`${who} lands on their own home and is offered only what the API allows`, async ({ page }) => {
    const refused: string[] = [];
    page.on('response', (r) => { if (r.status() === 403) refused.push(r.url()); });
    await signIn(page, who);
    if (HOME[who]) await expect(page.getByRole('heading', { level: 1, name: HOME[who] })).toBeVisible();
    else await expect(page.locator('.kpi-grid')).toBeVisible();

    for (const [action, path, name] of CONTROLS) {
      await page.goto(path);
      const ready = READY[path];
      if (ready) await expect(page.locator('main').getByText(ready).first()).toBeVisible();
      else await expect(page.getByRole('button', { name: 'Account menu' })).toBeVisible();
      const control = page.getByRole('button', { name });
      if (ACCESS[action]?.includes(who)) await expect(control.first(), `${action} on ${path}`).toBeVisible();
      else await expect(control, `${action} on ${path}`).toHaveCount(0);
    }
    expect(refused, 'no screen asks for something the role may not have').toEqual([]);
  });
}

test('the keyboard palette offers a viewer no new analysis', async ({ page }) => {
  await signIn(page, 'viewer');
  await page.getByRole('button', { name: 'Open command palette' }).click();
  await expect(page.getByRole('option', { name: 'Overview' })).toBeVisible();
  await expect(page.getByRole('option', { name: 'New analysis' })).toHaveCount(0);
});

test('a risk signer opens the waiting draft and is offered the risk leg only', async ({ page }) => {
  await signIn(page, 'risk');
  await page.getByRole('link', { name: 'Open for review' }).first().click();
  await expect(page.locator('[data-leg]')).toHaveCount(3);
  await expect(page.locator('[data-mine="true"]')).toHaveAttribute('data-leg', 'risk');
  await expect(page.getByRole('button', { name: /^Sign the/ })).toHaveText(['Sign the Risk leg']);
});
