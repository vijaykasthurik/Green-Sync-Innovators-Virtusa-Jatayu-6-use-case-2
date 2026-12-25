import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';

async function signIn(page: Page, who: string) {
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/signin/);
}

/** Each screen is compared with the API's own answer, so a value typed into a screen fails. */
async function dashboardAnswer(page: Page) {
  const r = await page.request.get('/api/admin/dashboard');
  expect(r.ok()).toBe(true);
  return r.json();
}

test('the approver home lists the runs that wait for a decision', async ({ page }) => {
  await signIn(page, 'approver');
  await page.goto('/');
  const rows = (await (await page.request.get('/api/overview/changes')).json()).items as {
    run_id: string; run_by: string; change: { id: string; title: string; needs_approval: boolean; history: unknown[]; can_decide: boolean; cannot_decide_reason: string | null };
  }[];
  const open = rows.filter((r) => r.change.needs_approval && !r.change.history.length);
  expect(open.map((r) => r.run_id)).toEqual(expect.arrayContaining(['r-00000000000000d2', 'r-000000000000005c']));
  const all = page.getByRole('button', { name: /^Show all/ });
  await expect(page.getByRole('region', { name: 'Ready for your decision' }).getByRole('listitem').first()).toBeVisible();
  if (await all.count()) await all.click();
  for (const { run_id, run_by, change } of open) {
    const row = page.getByRole('listitem').filter({ has: page.locator(`a[href^="/runs/${run_id}"][href$="#${change.id}"]`) });
    await expect(row).toContainText(change.title);
    if (change.can_decide) await expect(row).toContainText(`started by ${run_by}`);
    else await expect(row).toContainText(`You may not decide this one. ${change.cannot_decide_reason}`);
  }
});

test('the dashboard comparison is the one the API reports', async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/dashboard');
  const c = (await dashboardAnswer(page)).comparison.value;
  const box = page.locator('[data-three-way-compare="true"]');
  for (const side of ['circular', 'policy', 'rule'] as const) {
    await expect(box).toContainText(c[side].value ?? c[side].reason);
  }
  for (const [gutter, pair] of [['circular-policy', c.pairs.circular_policy], ['policy-rule', c.pairs.policy_rule]] as const) {
    const g = page.locator(`[data-gutter="${gutter}"]`);
    if (pair.status !== 'compared') await expect(g).toContainText(pair.reason);
    else await expect(g).toContainText(pair.differences.length ? 'differs' : 'aligned');
  }
});

test('the admin page gives every monitor its own reason, and has no button without a source', async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/admin');
  const d = await dashboardAnswer(page);
  expect(d.monitors.value.monitors.length).toBeGreaterThan(1);
  for (const m of d.monitors.value.monitors) {
    const row = page.locator(`[data-monitor="${m.name}"]`);
    await expect(row).toHaveAttribute('data-monitor-status', m.status);
    await expect(row).toContainText(m.reason);
  }
  await expect(page.getByText(d.rulebook_source.reason)).toBeVisible();
  await expect(page.getByRole('button', { name: /Fetch Rulebook/ })).toHaveCount(0);
});

test('the drafts page starts with no rule and reads the live version from the store', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto('/drafts');
  const id = page.getByLabel('Rule ID');
  await expect(id).toHaveValue('');
  const [rule] = (await (await page.request.get('/api/rules')).json()).items;
  await id.fill(rule.rule_id);
  await expect(page.getByText(`v${rule.live_version} is live`)).toBeVisible();
});
