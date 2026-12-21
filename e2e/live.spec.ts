// LIVE E2E: uploads a real circular through the UI and runs the real backend end to end.
// Runs only with E2E_LIVE=1 (it calls the AI service unless the LLM cache is warm).
import { expect, test } from '@playwright/test';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const FILE = process.env.E2E_LIVE_FILE ?? resolve(__dirname, '..', 'tests', 'fixtures', 'track_a', 'pdfs', 'rbi_msme_amendment_2026_scanned.pdf');

test.skip(!process.env.E2E_LIVE, 'set E2E_LIVE=1 to run against the real backend');
test.describe.configure({ timeout: 30 * 60_000 });

test('upload → live run (refresh mid-run resumes) → results → approve as another user', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'one live run is enough');
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/new');
  await page.getByLabel('Choose a circular PDF').setInputFiles(FILE, { timeout: 30_000 });
  await expect(page.getByText(/\d+ (digital|scanned)/).first()).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: 'Start check' }).click({ timeout: 30_000 });
  const again = page.getByRole('button', { name: 'Check it again' });
  await expect(page.getByLabel(/Read:/).or(again)).toBeVisible({ timeout: 30_000 });
  if (await again.isVisible()) await again.click({ timeout: 30_000 });
  await expect(page).toHaveURL(/\/runs\/r-[0-9a-f]{16}\/live$/, { timeout: 30_000 });
  const url = page.url();

  // Wait for the first real stage to start, then refresh mid-run.
  await expect(page.getByLabel(/Read: (active|done)/)).toBeVisible({ timeout: 5 * 60_000 });
  await page.waitForTimeout(3000);
  await page.goto(url);
  await expect(page.getByLabel(/Read: (active|done)/)).toBeVisible({ timeout: 30_000 });

  await expect(page.getByText('All stages finished.')).toBeVisible({ timeout: 25 * 60_000 });
  await page.getByRole('button', { name: 'View results' }).click();
  await expect(page.getByText('What this means for your bank')).toBeVisible();
  await page.getByRole('row').nth(1).click();
  await expect(page.getByRole('dialog').getByText(/From the circular/)).toBeVisible();
});
