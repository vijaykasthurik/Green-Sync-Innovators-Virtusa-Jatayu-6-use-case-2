// A bank policy and a circular, made for this, through every screen of the product.
// scripts/make_specimen_pair.py says what each clause is there to test.
import { expect, test, type Browser, type Page } from '@playwright/test';
import { resolve } from 'node:path';
import { as as signedIn, left, ruleLife } from '../lifecycle/steps';

const PAIR = resolve(__dirname, '../../tests/fixtures/specimen_pair');
const QUOTE = 'Banks shall not obtain collateral security for loans up to Rs. 20 lakh';
// Text that only appears when a value went missing or was printed raw.
const BROKEN = /\bNaN\b|\bundefined\b|\[object Object\]|Invalid Date|\bvv\d|\{'|=None\b/;

const problems: string[] = [];

/** Signs in, and from then on notes every script error, failed request and broken value. */
async function as(browser: Browser, who: string): Promise<Page> {
  const page = await signedIn(browser, who);
  page.on('pageerror', (e) => problems.push(`${who} ${page.url()}: ${e.message}`));
  page.on('console', (m) => m.type() === 'error' && problems.push(`${who} ${page.url()}: ${m.text()}`));
  page.on('response', (r) => r.status() >= 400 && problems.push(`${who} ${page.url()}: ${r.status()} ${r.url()}`));
  return page;
}

test('the specimen policy and circular, through the whole product', async ({ browser }, info) => {
  const shot = async (page: Page, name: string) => {
    // Finished loading and fading in: a picture taken earlier would show, and check, an empty page.
    await expect(page.locator('main h1').first()).toBeVisible();
    await expect(page.locator('main [role="status"][aria-label^="Loading"]')).toHaveCount(0);
    await page.waitForTimeout(700);
    await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });
    const text = await page.locator('main').innerText();
    const found = BROKEN.exec(text);
    if (found) problems.push(`${name}: “${text.slice(Math.max(0, found.index - 40), found.index + 40)}”`);
  };
  let run = '';

  await test.step('the analyst sees what will be compared before starting', async () => {
    const page = await as(browser, 'analyst');
    await shot(page, '00-analyst-home-empty');
    await page.goto('/new');
    await expect(page.locator('[data-pair="circular_policy"]')).toContainText('will not run');
    await page.getByRole('radio', { name: 'Upload a policy' }).check();
    await page.getByLabel('Choose a policy PDF').setInputFiles(`${PAIR}/specimen_policy.pdf`);
    await page.getByLabel('Choose a circular PDF').setInputFiles(`${PAIR}/specimen_circular.pdf`);
    await expect(page.getByText('3 of 3 comparisons will run.')).toBeVisible();
    await expect(page.getByText('none', { exact: true })).toHaveCount(2); // neither needs optical reading
    await shot(page, '01-new');
    await page.getByRole('button', { name: 'Start — dive in' }).click();
    await expect(page).toHaveURL(/\/runs\/r-[0-9a-f]+/);
    run = /runs\/(r-[0-9a-f]+)/.exec(page.url())![1]!;
    await expect
      .poll(async () => ((await (await page.request.get(`/api/runs/${run}`)).json()) as { status: string }).status, { timeout: 600_000, intervals: [1000] })
      .toBe('succeeded');
    await expect(page.getByText(/chain ok/).first()).toBeVisible();
    await shot(page, '02-live-steps');
    await page.getByRole('button', { name: 'Graph', exact: true }).click();
    await shot(page, '03-live-graph');
    await page.context().close();
  });

  await test.step('the results hold what the two documents say', async () => {
    const page = await as(browser, 'analyst');
    const main = page.locator('main');
    await page.goto(`/runs/${run}?tab=obligations`);
    for (const id of ['F-001', 'F-002', 'F-003']) await expect(main.getByText(id).first()).toBeVisible();
    await expect(main.getByText(/20,270,401/)).toHaveCount(0); // a date is not a limit
    await page.getByRole('tab', { name: 'Debate' }).or(page.getByRole('button', { name: 'Debate' })).click();
    await shot(page, '04-obligations');

    await page.goto(`/runs/${run}?tab=comparisons`);
    const drawn = page.getByRole('group', { name: 'Circular, policy and rule for F-001' });
    // Circular and policy both say Rs. 20 lakh. The live rule is the one that parts.
    await expect(drawn.locator('[data-branch-node="circular-threshold"]')).toHaveAttribute('data-state', 'done');
    await expect(drawn.locator('[data-branch-node="policy-threshold"]')).toHaveAttribute('data-state', 'done');
    await expect(drawn.locator('[data-branch-node="rule-threshold"]')).toHaveAttribute('data-state', 'differs');
    await shot(page, '05-comparison-rule');
    await page.getByRole('combobox').selectOption({ index: 1 });
    // Three working days against seven. No rule covers it, so there is nothing to compare with one.
    const ack = page.getByRole('group', { name: 'Circular, policy and rule for F-002' });
    await expect(ack.locator('[data-branch-node="policy-threshold"]')).toHaveAttribute('data-state', 'differs');
    await expect(ack.locator('[data-branch-node="rule"]')).toHaveAttribute('data-state', 'skipped');
    await shot(page, '06-comparison-policy');

    await page.goto(`/runs/${run}?tab=changes`);
    await expect(main.getByText('Before → After').first()).toBeVisible();
    await shot(page, '07-changes');
    await page.goto(`/runs/${run}?tab=gaps`);
    await expect(main.getByText(/The Authority/).first()).toBeVisible(); // clause 5 binds the regulator
    await shot(page, '08-gaps');
    await page.goto(`/runs/${run}?tab=audit`);
    await expect(main.getByText('verify_chain() = true')).toBeVisible();
    await page.goto(`/runs/${run}/pages/1`);
    await shot(page, '09-page');
    await page.context().close();
  });

  await test.step('the store now holds the policy, and says it will not be read again', async () => {
    const page = await as(browser, 'analyst');
    await page.goto('/new');
    await page.getByRole('radio', { name: /specimen policy/i }).check();
    await expect(page.getByText('yes, and it will not be read again')).toBeVisible();
    await page.getByLabel('Choose a circular PDF').setInputFiles(`${PAIR}/specimen_circular.pdf`);
    await expect(page.getByText(/Same sha256 analysed/)).toBeVisible();
    await shot(page, '10-new-stored');
    await page.context().close();
  });

  await test.step('nobody is told anything waits that does not', async () => {
    for (const who of ['compliance', 'risk', 'it', 'viewer', 'admin', 'approver']) {
      const page = await as(browser, who);
      await shot(page, `11-${who}-before`);
      await page.context().close();
    }
  });

  await test.step('the approver home lists every change that waits', async () => {
    const page = await as(browser, 'approver');
    const { counts } = (await (await page.request.get(`/api/runs/${run}`)).json()) as { counts: { changes_pending: number } };
    await expect(page.getByRole('heading', { name: `Ready for your decision (${counts.changes_pending})` })).toBeVisible();
    await page.context().close();
  });

  await ruleLife(browser, shot, { run, quote: QUOTE });

  await test.step('each role’s first screen after it all', async () => {
    for (const who of ['analyst', 'approver', 'compliance', 'risk', 'it', 'admin', 'viewer']) {
      const page = await as(browser, who);
      await shot(page, `20-${who}-after`);
      await page.context().close();
    }
  });

  console.log(`Steps no screen reaches:\n  ${left.join('\n  ')}`);
  expect([...new Set(problems)]).toEqual([]);
});
