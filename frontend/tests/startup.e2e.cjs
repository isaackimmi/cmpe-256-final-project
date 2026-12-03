// Deterministic startup regression checks; API responses are intentionally mocked.
// Run against `npm run start`: QA_BASE_URL=http://localhost:3000 node tests/startup.e2e.cjs
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const URL = process.env.QA_BASE_URL || 'http://127.0.0.1:3000';
const destination = { id: 'Q35765', name: 'Kyoto', country: 'Japan' };
const place = name => ({ id: name === 'Gunnersbury Park' ? 'foursquare:4d52bfb4e02754813108b8b6' : 'foursquare:4b7ffcd1f964a520e94830e3', name, tripworld_region_id: 'Q35765', lng: 135.77, lat: 35.01 });
const sample = p => p.getByRole('button', { name: 'Try a sample trip', exact: true });
const input = p => p.getByRole('combobox', { name: 'Destination', exact: true });
const submit = p => p.getByRole('button', { name: 'Find places', exact: true });

(async () => {
  const browser = await chromium.launch({ ...(process.env.QA_CHROMIUM ? { executablePath: process.env.QA_CHROMIUM } : {}), headless: true, args: ['--no-sandbox'] });
  try {
    for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      const context = await browser.newContext({ viewport });
      const page = await context.newPage();
      const requests = [];
      let mode = 'failure';
      let release;
      let gate;
      await page.route('**/api/**', async route => {
        const url = new globalThis.URL(route.request().url());
        requests.push(url.pathname + url.search);
        if (mode === 'held') await gate;
        const failure = mode === 'failure';
        const item = url.pathname.includes('destinations') ? (url.searchParams.get('q') === 'London' ? { id: 'Q84', name: 'London', country: 'UK' } : destination) : place(url.searchParams.get('q'));
        await route.fulfill({ status: failure ? 503 : 200, contentType: 'application/json',
          body: JSON.stringify(failure ? { error: 'Backend unavailable' } : { items: [item], next_offset: null }) });
      });
      await page.goto(URL);
      await sample(page).waitFor();
      await input(page).waitFor();
      await page.waitForTimeout(500);
      assert.equal(await input(page).inputValue(), '');
      assert(await submit(page).isDisabled());
      assert.deepEqual(requests, [], 'startup must not depend on API requests');

      await sample(page).click();
      await page.locator('[data-toast]').filter({ hasText: 'sample trip' }).waitFor();
      assert.equal(requests.length, 4, 'sample failure must not automatically retry');
      assert(await input(page).isEnabled(), 'failed sample must leave the form usable');

      mode = 'held';
      gate = new Promise(resolve => { release = resolve; });
      await sample(page).click();
      await input(page).fill('My own destination');
      mode = 'success';
      release();
      await sample(page).waitFor();
      assert.equal(await input(page).inputValue(), 'My own destination', 'late sample must preserve user edits');
      assert(await submit(page).isDisabled());

      await input(page).fill('');
      await page.keyboard.press('Tab');
      await sample(page).click();
      await page.getByRole('button', { name: 'Change destination: Kyoto', exact: true }).waitFor();
      assert(await submit(page).isEnabled(), 'explicit sample should populate destination and real place IDs');
      assert.equal(await page.getByRole('list', { name: 'Selected past places' }).locator('li').count(), 2);
      console.log(`PASS ${viewport.width}px: no startup API calls; sample failure, stale response, and success`);
      await context.close();
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
