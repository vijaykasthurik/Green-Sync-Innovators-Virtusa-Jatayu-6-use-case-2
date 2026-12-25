// What the flows share: signing in, and a rule's life from an accepted change to a rollback.
// A step that no screen reaches goes through `apiOnly`, which says so.
import { expect, test, type Browser, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
export const RULE = 'RULE-MSE-COLLATERAL-01';
export type Shot = (page: Page, name: string) => Promise<void>;

export async function as(browser: Browser, who: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/signin/);
  return page;
}

export const left: string[] = []; // every point where the browser was not enough

/** Requests of a signed-in person, for a step that has no screen. */
export async function apiOnly(browser: Browser, who: string, step: string) {
  left.push(`${step} (${who})`);
  const { request } = await browser.newContext();
  const login = await request.post('/api/auth/login', { data: { email: `${who}@e2e.test`, password: PW } });
  const headers = { 'x-csrf-token': ((await login.json()) as { csrf: string }).csrf };
  return async (url: string, data: object = {}) => {
    const r = await request.post(url, { data, headers });
    expect(r.ok(), `${url}: ${await r.text()}`).toBeTruthy();
    return (await r.json()) as Record<string, unknown>;
  };
}

/** An accepted change becomes a draft, is signed, runs beside the live rule, is rolled out, and back. */
export async function ruleLife(browser: Browser, shot: Shot, { run, quote }: { run: string; quote: string }) {
  let version = 0;
  let before = 0;

  await test.step('an approver accepts the change', async () => {
    const page = await as(browser, 'approver');
    await expect(page.getByRole('heading', { name: 'Changes waiting for review' })).toBeVisible();
    await shot(page, '04-approver-home');
    await page.goto(`/runs/${run}?tab=changes`);
    await page.getByRole('button', { name: /^accept$/i }).first().click();
    const confirm = page.getByRole('dialog').getByRole('button', { name: /accept|confirm/i });
    if (await confirm.count()) await confirm.first().click();
    await expect(page.getByRole('region', { name: 'Rule draft' })).toBeVisible();
    await shot(page, '05-accepted');
    await page.context().close();
  });

  await test.step('the analyst creates the draft and backtests it', async () => {
    const page = await as(browser, 'analyst');
    await page.goto(`/runs/${run}?tab=changes`);
    await page.getByRole('button', { name: 'Create this draft' }).click();
    const panel = page.getByRole('region', { name: 'Rule draft' });
    await expect(panel).toContainText('Rule draft created');
    await expect(panel).toContainText(quote);
    const text = await panel.innerText();
    version = Number(new RegExp(`${RULE} v(\\d+)`).exec(text)![1]);
    before = Number(/Starts from v(\d+)/i.exec(text)![1]);
    await shot(page, '06-draft');
    await page.goto('/drafts');
    await page.getByRole('button', { name: 'Run backtest' }).click();
    await expect(page.getByRole('alert')).toContainText('Backtest completed');
    await shot(page, '07-backtest');
    await page.context().close();
  });

  for (const leg of ['compliance', 'risk', 'it']) {
    await test.step(`${leg} signs its own leg`, async () => {
      const page = await as(browser, leg);
      await page.getByRole('link', { name: 'Open for review' }).first().click();
      await expect(page.getByText(quote)).toBeVisible();
      await shot(page, `08-sign-${leg}`);
      await page.getByRole('button', { name: /^Sign the/ }).click();
      await expect(page.getByRole('alert')).toContainText('signature is recorded');
      await page.context().close();
    });
  }

  await test.step('shadow runs and sees enough traffic', async () => {
    const decide = await apiOnly(browser, 'analyst', 'send lending decisions through the shadow run');
    const admin = await as(browser, 'admin');
    await admin.goto('/admin');
    await admin.getByRole('region', { name: 'Ready for a shadow run' }).getByRole('button', { name: 'Start the shadow run' }).click();
    await expect(admin.getByText(`The shadow run of ${RULE} v${version} has started.`)).toBeVisible();
    await shot(admin, '09-admin-shadow-started');
    for (let i = 0, met = false; !met; i++) {
      expect(i, 'the shadow run never saw enough').toBeLessThan(1000);
      await decide('/api/mockbank/decide', {
        rule_id: RULE, customer_id: `CUST-${i}`, facility_amount: (4 + (i % 20)) * 100_000,
        borrower_class: 'MSE', purpose: 'business', sector: 'trade',
      });
      if (i % 50 === 49) met = ((await (await admin.request.get(`/api/shadow/${RULE}/${version}`)).json()) as { coverage_met: boolean }).coverage_met;
    }
    await admin.context().close();
  });

  await test.step('the admin moves the first stage', async () => {
    const page = await as(browser, 'admin');
    await page.goto('/admin');
    await page.getByRole('button', { name: /^Stage 5 percent/ }).click();
    await expect(page.getByText('Rollout stage updated to 5%')).toBeVisible();
    await shot(page, '10-stage-5');
    await page.context().close();
  });

  await test.step('staff report a critical issue for a borrower', async () => {
    // Only a borrower the rule has decided about can report on it, and no screen takes an application.
    const { cohort } = (await (await (await as(browser, 'admin')).request.get(`/api/rollout/${RULE}`)).json()) as { cohort: string[] };
    const decide = await apiOnly(browser, 'analyst', 'send the loan application of a borrower in the first stage');
    await decide('/api/mockbank/decide', {
      rule_id: RULE, user_id: cohort[0], facility_amount: 1_000_000, borrower_class: 'MSE', purpose: 'business', sector: 'trade',
    });
    const page = await as(browser, 'analyst');
    await page.goto('/users');
    await expect(page.getByRole('button', { name: /Report an issue for/i }).first()).toBeVisible();
    await shot(page, '11-users');
    await page.getByRole('button', { name: /Report an issue for/i }).first().click();
    await page.getByLabel(/what happened/i).fill('Collateral was asked for');
    await page.getByRole('radio', { name: /critical/i }).check();
    await page.getByRole('button', { name: 'Hold to submit critical issue report' }).focus();
    await page.keyboard.down('Space');
    await page.waitForTimeout(800);
    await page.keyboard.up('Space');
    await expect(page.locator('[data-issue-confirmed="true"]')).toBeVisible();
    await page.context().close();
  });

  await test.step('the issue blocks the next stage, and the admin rolls back', async () => {
    const page = await as(browser, 'admin');
    await page.goto('/admin');
    await expect(page.getByRole('button', { name: /Stage 25 percent/i })).toBeDisabled();
    await expect(page.getByText(/Blocked by gate: open critical issue/i)).toBeVisible();
    await shot(page, '12-blocked');
    const hold = page.getByRole('region', { name: 'Rollout stage control' }).getByRole('button', { name: /roll back/i });
    await hold.focus();
    await page.keyboard.down('Space');
    await page.waitForTimeout(1200);
    await page.keyboard.up('Space');
    await expect(page.getByText(`Rolled back ${RULE} to previous version.`)).toBeVisible();
    await expect(hold, 'nothing is left to roll back').toBeDisabled();
    await shot(page, '13-rolled-back');
    const live = (await (await page.request.get(`/api/rules/${RULE}`)).json()) as { version: number };
    expect(live.version).toBe(before);
    await page.context().close();
  });

  await test.step('a viewer sees the rule and the check', async () => {
    const page = await as(browser, 'viewer');
    await expect(page.getByRole('heading', { name: 'Circular checks and rules' })).toBeVisible();
    await shot(page, '14-viewer-home');
    await page.goto(`/runs/${run}?tab=audit`);
    await expect(page.locator('main').getByText('rule_draft_created').or(page.locator('main').getByText(/chain/i)).first()).toBeVisible();
    await shot(page, '15-audit');
    await page.context().close();
  });
}
