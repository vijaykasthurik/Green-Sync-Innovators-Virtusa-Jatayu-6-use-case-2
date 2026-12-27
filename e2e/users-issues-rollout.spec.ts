import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';

async function signIn(page: Page, who: string) {
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  // The admin's home sends them on to /dashboard.
  await expect(page).toHaveURL(who === 'admin' ? /\/dashboard$/ : /\/$/);
}

/**
 * Required E2E flow from 2_TASK.md:
 * 1. Sign in and open the Users Page (/users)
 * 2. Report a critical issue via press-and-hold
 * 3. Sign in as an admin and confirm it appears in the Admin Issue Queue (/admin)
 * 4. Try to advance rollout to 50% and verify refusal naming the blocking gate
 *
 * Requires a live backend serving /api/demo/users, /api/issues, /api/rollout, and /api/admin/events.
 */
test.describe('Users -> Critical Issue -> Admin Queue -> Rollout Gate', () => {
  test('reports a critical issue and blocks advancing rollout to 50%', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await signIn(page, 'analyst');

    await page.goto('/users');
    await expect(page.getByRole('heading', { name: 'Borrower cohort' })).toBeVisible();

    // Open the issue report flow for the first user
    await page.getByRole('button', { name: /Report an issue for/i }).first().click();
    await page.getByLabel(/what happened/i).fill('Collateral demanded below 25L');
    await page.getByRole('radio', { name: /critical/i }).check();

    // Hold Space to confirm the critical report
    const holdSubmit = page.getByRole('button', { name: 'Hold to submit critical issue report' });
    await holdSubmit.focus();
    await page.keyboard.down('Space');
    await page.waitForTimeout(800);
    await page.keyboard.up('Space');

    // Persistent issue reference must appear
    await expect(page.locator('[data-issue-confirmed="true"]')).toBeVisible();

    // The queue belongs to the admin, so the admin signs in to act on it
    await page.getByRole('button', { name: 'Account menu' }).click();
    await page.getByRole('menuitem', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/signin$/);
    await signIn(page, 'admin');

    // Navigate to Admin and verify issue is visible and rollback is armed
    await page.goto('/admin');
    await expect(page.locator('[data-issue-queue="true"]')).toHaveAttribute('data-rollback-armed', 'true');
    await expect(page.getByText('Collateral demanded below 25L')).toBeVisible();

    // Attempt to advance to 50% and verify the gate refusal is shown
    const stage50 = page.getByRole('button', { name: /Stage 50 percent/i });
    await expect(stage50).toBeDisabled();
    await expect(page.getByText(/Blocked by gate: open critical issue/i)).toBeVisible();
    // The monitor says so too, with its own reason
    const monitor = page.locator('[data-monitor="critical issues"]');
    await expect(monitor).toHaveAttribute('data-monitor-status', 'red');
    await expect(monitor).toContainText(/open critical issue/i);
  });
});
