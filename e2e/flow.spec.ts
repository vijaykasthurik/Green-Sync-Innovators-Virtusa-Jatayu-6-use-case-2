// Deterministic E2E over REAL recorded backend runs (seeded by e2e/seed_api_data.py).
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const DIGITAL = 'r-00000000000000d1';
const SCANNED = 'r-000000000000005c';
const MATRIX = resolve(__dirname, '..', 'storage', 'e2e-api', 'matrix');

async function signIn(page: Page, who: string) {
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
}

function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text());
  });
  return errors;
}

async function axe(page: Page) {
  await page.waitForTimeout(700); // let enter animations settle so contrast is measured at rest
  const r = await new AxeBuilder({ page }).analyze();
  const bad = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(bad.map((v) => `${v.id}: ${v.nodes.slice(0, 6).map((n) => `${n.target.join(" ")} [${(n.any[0]?.message ?? "").slice(0, 90)}]`).join(" | ")}`)).toEqual([]);
}

test('sign in shows a clear error, then succeeds without console errors', async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto('/signin');
  await axe(page);
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill('wrong-password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toHaveText('That e-mail and password do not match.');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Asha');
  expect(errors.filter((e) => !e.includes('401'))).toEqual([]);
});

test('results → drawer → PDF highlight', async ({ page }) => {
  const errors = trackErrors(page);
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}`);
  await expect(page.getByText('What this means for your bank')).toBeVisible();
  await expect(page.getByText('Needs your review').first()).toBeVisible();
  // Honesty: not checked never looks like no differences
  await expect(page.getByText('Not checked — the policy comparison service was not running').first()).toBeVisible();
  await expect(page.getByText(/differences?$/).first()).toBeVisible();
  await axe(page);
  await page.getByRole('row').nth(1).click();
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByText('From the circular, page 1')).toBeVisible();
  await expect(drawer.getByText('First vs second reader')).toBeVisible();
  await expect(drawer.getByText('Second opinion')).toBeVisible();
  await axe(page);
  await drawer.getByRole('button', { name: 'Show in document' }).click();
  await expect(drawer.getByTestId('pdf-highlight').first()).toBeVisible({ timeout: 20_000 });
  await expect(drawer.getByText('Page 1 of 2')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(drawer).toBeHidden();
  expect(errors).toEqual([]);
});

test('keyboard only: open a requirement from the table', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}`);
  const firstRow = page.getByRole('row').nth(1);
  await firstRow.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(firstRow).toBeFocused();
});

test('live run screen rebuilds from replay and survives refresh', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}/live`);
  await expect(page.getByText('All stages finished.')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByLabel('Read: done')).toBeVisible();
  await expect(page.getByLabel('Suggested changes: done')).toBeVisible();
  await axe(page);
  await page.goto(`/runs/${DIGITAL}/live`); // a fresh load: state is rebuilt from the replay
  await expect(page.getByText('All stages finished.')).toBeVisible({ timeout: 20_000 });
  await page.getByRole('button', { name: /technical log/i }).click();
  await expect(page.getByRole('log')).toContainText('First reader listed');
  await expect(page.getByRole('log')).not.toContainText(/typhoon|ocria|nvidia/i);
});

test('maker-checker: the starter cannot approve, a different approver can, audit shows it', async ({ page }, info) => {
  // Both browser projects share one seeded server: each approves a different change.
  const changeId = info.project.name === 'firefox' ? 'CH-002' : 'CH-001';
  // approver started the scanned run → blocked in the UI (and the API)
  await signIn(page, 'approver');
  await page.goto(`/runs/${SCANNED}/changes`);
  await expect(page.getByText('You started this check, so another approver must decide (maker-checker).').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Approve' })).toHaveCount(0);

  // analyst cannot decide at all
  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/signin$/);
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}/changes`);
  await expect(page.getByText('Only an approver can decide on suggested changes.').first()).toBeVisible();

  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/signin$/);
  await signIn(page, 'approver2');
  await page.goto(`/runs/${DIGITAL}/changes`);
  await axe(page);
  const card = page.locator('li', { hasText: changeId });
  await card.getByLabel(/Note for the record/).fill('Checked against the circular.');
  await card.getByRole('button', { name: 'Approve' }).click();
  await expect(card.getByText("Approved — recorded. The rule is updated through the bank's change process.")).toBeVisible();
  await expect(card.getByText('Note: Checked against the circular.')).toBeVisible();

  await page.goto(`/runs/${DIGITAL}/audit`);
  await expect(page.getByText('Record complete and untampered')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Bina Approver' }).first()).toBeVisible();
  await expect(page.getByText(new RegExp(`${changeId}: approved`))).toBeVisible();
  await axe(page);
});

test.describe('upload matrix through the UI', () => {
  const cases: [string, RegExp][] = [
    ['empty.pdf', /empty \(0 bytes\)/],
    ['letter.docx.pdf', /not a PDF file/],
    ['corrupt.pdf', /damaged/],
    ['locked.pdf', /password-protected/],
  ];
  for (const [file, msg] of cases) {
    test(`rejects ${file} with a clear message`, async ({ page }) => {
      await signIn(page, 'analyst');
      await page.goto('/new');
      await page.getByLabel('Choose a circular PDF').setInputFiles(resolve(MATRIX, file));
      await expect(page.getByRole('alert')).toContainText(msg);
      await expect(page.getByRole('button', { name: 'Start check' })).toBeDisabled();
    });
  }

  test('accepts a Tamil/Hindi file name and shows real page types', async ({ page }) => {
    await signIn(page, 'analyst');
    await page.goto('/new');
    await page.getByLabel('Choose a circular PDF').setInputFiles(resolve(MATRIX, 'சுற்றறிக்கை_परिपत्र.pdf'));
    await expect(page.getByText('சுற்றறிக்கை_परिपत्र.pdf')).toBeVisible();
    await expect(page.getByText(/2\s*scanned/)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole('button', { name: 'Start check' })).toBeEnabled();
    await axe(page);
  });

  test('161-page PDF shows page-type progress from real counts', async ({ page }) => {
    await signIn(page, 'analyst');
    await page.goto('/new');
    await page.getByLabel('Choose a circular PDF').setInputFiles(resolve(MATRIX, 'rbi_161_pages.pdf'));
    await expect(page.getByText('161 pages')).toBeVisible();
    await expect(page.getByText(/Page \d+ of 161/)).toBeVisible();
  });

  test('duplicate file points to the earlier result', async ({ page }) => {
    await signIn(page, 'analyst');
    await page.goto('/new');
    await page.getByLabel('Choose a circular PDF').setInputFiles(resolve(MATRIX, 'duplicate.pdf'));
    await expect(page.getByText(/This exact file was already checked/)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open the earlier result' })).toHaveAttribute('href', `/runs/${DIGITAL}`);
  });
});

test('every main screen passes axe (no serious/critical)', async ({ page }) => {
  await signIn(page, 'admin');
  for (const path of ['/', '/new', '/runs', '/reference', '/audit', '/how-it-works', `/runs/${SCANNED}`, `/runs/${SCANNED}/audit`]) {
    await page.goto(path);
    await expect(page.locator('main h1').first()).toBeVisible();
    await axe(page);
  }
});
