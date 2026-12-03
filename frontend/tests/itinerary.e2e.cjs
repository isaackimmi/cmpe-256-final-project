// Real catalog/ranking; chat replies are held/mocked to exercise the UI lifecycle.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const URL = process.env.QA_BASE_URL || 'http://127.0.0.1:3142';
const OUT = process.env.QA_OUTPUT_DIR || '/tmp/tripworld-buddy-ui-qa';
const FIXTURE_API = process.env.QA_FIXTURE_API === '1';
// CI-only fabricated catalog/ranking: tests the browser/session contract, not model quality.
const FIXTURE_RESULTS = { model_version: 'ci-fixture', results: Array.from({ length: 10 }, (_, i) => ({
  id: `ci-stop-${i}`, name: `Sample place ${i + 1}`, category: ['Park', 'Museum', 'Shrine'][i % 3],
  locality: 'Kyoto', tripworld_region_id: 'Q35765', lat: 35 + i * 0.001, lng: 135.76,
  rank: i + 1, explanation: 'Synthetic recommendation for browser contract checks.',
})) };
const LEGACY_NOTE = 'An earlier verbose response that should stay available without overwhelming the day plan. '.repeat(8);
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const browser = await chromium.launch();
  try {
    for (const mobile of [false, true]) {
      const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
      const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile, reducedMotion: mobile ? 'reduce' : 'no-preference' });
      const page = await context.newPage();
      const requests = [], releases = [];
      let initial, failNext = false;
      if (FIXTURE_API) {
        for (const catalog of ['destinations', 'places', 'home-regions']) {
          await page.route(`**/api/${catalog}/search*`, route => {
            const q = new globalThis.URL(route.request().url()).searchParams.get('q');
            const item = catalog === 'places' ? {
              id: q === 'Gunnersbury Park' ? 'foursquare:4d52bfb4e02754813108b8b6' : 'foursquare:4b7ffcd1f964a520e94830e3',
              name: q, tripworld_region_id: 'Q84', lat: 51.5, lng: -0.2, category: 'Park',
            } : { id: q === 'London' ? 'Q84' : 'Q35765', name: q, country: q === 'London' ? 'UK' : 'Japan' };
            return route.fulfill({ json: { items: [item], next_offset: null } });
          });
        }
      }
      await page.route('**/api/agent/chat', async route => {
        const req = route.request().postDataJSON();
        const call = requests.length;
        const pool = initial;
        requests.push(req);
        if (failNext) {
          failNext = false;
          return route.fulfill({ status: 503, json: { detail: 'Simulated planner offline. Please retry.' } });
        }
        await new Promise(resolve => { releases[call] = resolve; });
        const ids = req.history.length ? [0, 2, 3, 4, 6, 7] : [0, 1, 2, 3, 4, 5];
        const results = ids.map((i, n) => ({ ...pool.results[i], rank: n + 1 }));
        await route.fulfill({ json: {
          model_version: pool.model_version, results, accepted_context: `ui-test-token-${call}`,
          added_place_ids: results.map(s => s.id).filter(id => !req.current_place_ids.includes(id)),
          removed_place_ids: req.current_place_ids.filter(id => !results.some(s => s.id === id)),
          update_summary: 'Your days are ready.', title: 'Two easy days',
          message: call === 0 ? LEGACY_NOTE : 'Your favorite stays, with a new place to explore.',
          stops: results.map((p, n) => ({ ...p, day: n < 3 ? 1 : 2, period: ['Morning', 'Afternoon', 'Evening'][n % 3],
            description: `${p.category || 'A local stop'} to explore at your own pace. ${n % 3 === 0 ? 'Start the day with a little time to wander.' : n % 3 === 1 ? 'Leave room to take a break along the way.' : 'A final stop to round off your day.'}` })),
        } });
      });
      // Backend tests cover real token reuse; these intentionally fake tokens.
      await page.route('**/api/recommendations', async route => {
        if (route.request().postDataJSON().accepted_context) return route.fulfill({ json: initial });
        if (FIXTURE_API) {
          initial = FIXTURE_RESULTS;
          return route.fulfill({ json: initial });
        }
        const response = await route.fetch();
        initial = await response.json();
        return route.fulfill({ response });
      });
      await page.goto(URL);
      if (mobile) await page.getByRole('button', { name: 'Switch to dark mode', exact: true }).click();
      const find = page.getByRole('button', { name: 'Find places', exact: true });
      const open = page.getByRole('button', { name: 'Build itinerary', exact: true });
      const dialog = page.getByRole('dialog');
      const composer = page.getByRole('textbox', { name: 'Message your travel buddy' });
      const rate = (i, action) => page.getByRole('button', { name: `${action} ${initial.results[i].name}`, exact: true });
      const send = () => page.getByRole('button', { name: 'Update plan', exact: true });
      const close = () => page.getByRole('button', { name: 'Close itinerary', exact: true }).click();
      async function openFresh() {
        const request = page.waitForRequest('**/api/agent/chat');
        await open.click();
        await request;
      }
      async function sendHeld() {
        const wait = page.waitForRequest('**/api/agent/chat');
        await send().click();
        await wait;
        await page.waitForFunction(() => document.querySelector('#planner-message')?.disabled);
      }
      async function freshSearch() {
        await close();
        await page.getByRole('button', { name: 'Edit trip', exact: true }).click();
        await find.click();
      }
      await page.getByRole("button", { name: "Try a sample trip", exact: true }).click();
      await find.click();
      await openFresh();
      assert.equal(requests.length, 1);
      assert.match(requests[0].message, /first itinerary/);
      assert.deepEqual(requests[0].feedback, []);
      assert.deepEqual(requests[0].history, []);
      assert.equal(await dialog.getByRole('article').count(), 0);
      assert.equal(await dialog.getByRole('button', { name: /^Like / }).count(), 0);
      assert.equal(await composer.count(), 0);
      await dialog.getByRole('heading', { name: 'Your first days are taking shape' }).waitFor();
      await close(); await open.click();
      assert.equal(requests.length, 1, 'Reopening a pending first plan must not start another call');
      const mode = mobile ? 'mobile' : 'desktop';
      await page.screenshot({ path: path.join(OUT, `${mode}-loading.png`) });
      releases[0]();
      await dialog.getByRole('heading', { name: 'Two easy days' }).waitFor();
      assert.equal(await dialog.getByText(LEGACY_NOTE, { exact: true }).isVisible(), false);
      assert.equal(await composer.inputValue(), '');
      assert.equal(await dialog.getByText(requests[0].message, { exact: true }).count(), 0, 'Bootstrap prompt is not a user-typed message');
      await rate(0, 'Like').click(); await rate(1, 'Dislike').click();
      assert.equal(requests.length, 1, 'Votes remain staged until the next round');
      await close(); await open.click();
      assert.equal(requests.length, 1);
      assert.equal(await rate(0, 'Like').getAttribute('aria-pressed'), 'true');
      await composer.fill('Swap this one, keep my favorite');
      await sendHeld();
      assert.equal(requests[1].history.length, 2);
      assert.equal(requests[1].feedback.length, 2);
      assert(await rate(0, 'Like').isDisabled());
      releases[1]();
      await dialog.getByText('New addition', { exact: true }).first().waitFor();
      assert.equal(await rate(0, 'Like').getAttribute('aria-pressed'), 'true');
      assert.equal(await dialog.getByRole('button', { name: `Like ${initial.results[1].name}`, exact: true }).count(), 0);
      await dialog.getByText('Earlier plan · Two easy days', { exact: true }).click();
      assert.equal(await dialog.getByText(`You: ${requests[0].message}`, { exact: true }).count(), 0);
      await dialog.getByText('Earlier plan · Two easy days', { exact: true }).click();
      failNext = true;
      await composer.fill('Try another version'); await send().click();
      await dialog.getByRole('alert').waitFor();
      assert.equal(await composer.inputValue(), 'Try another version');
      assert.equal(await dialog.getByRole('heading', { name: 'Two easy days' }).count(), 1);
      const retry = page.waitForRequest('**/api/agent/chat');
      await page.getByRole('button', { name: 'Retry', exact: true }).click(); await retry;
      assert.deepEqual(requests[2], requests[3]); releases[3]();
      await composer.waitFor({ state: 'visible' });
      await page.waitForFunction(() => !document.querySelector('#planner-message')?.disabled);
      const firstDay = dialog.getByRole('region', { name: 'Day 1', exact: true });
      const secondDay = dialog.getByRole('region', { name: 'Day 2', exact: true });
      assert.equal(await firstDay.getByRole('article').count(), 3);
      assert.equal(await secondDay.getByRole('article').count(), 3);
      assert.equal(await dialog.getByText('Your favorite stays, with a new place to explore.', { exact: true }).isVisible(), true);
      await dialog.getByRole('button', { name: 'Day 2, 3 stops', exact: true }).click();
      const top = await dialog.locator('[aria-label="Planning conversation"]').evaluate(el => el.parentElement.getBoundingClientRect().top);
      assert(Math.abs((await secondDay.boundingBox()).y - top - 20) < 2);
      await dialog.getByRole('button', { name: 'Day 1, 3 stops', exact: true }).click();
      const colors = await firstDay.locator('li > div:first-child').evaluateAll(els => els.slice(0,3).map(el => getComputedStyle(el).color));
      assert.equal(new Set(colors).size, 3, 'Periods have three distinct semantic colors');
      const box = await dialog.boundingBox();
      const header = await dialog.getByRole('heading', { name: /Your .* travel buddy/ }).boundingBox();
      assert(header.y >= box.y);
      assert(box.x >= 0 && box.y >= 0 && box.x + box.width <= viewport.width + 1 && box.y + box.height <= viewport.height + 1);
      assert.equal(await dialog.evaluate(el => el.scrollWidth > el.clientWidth), false);
      await page.screenshot({ path: path.join(OUT, `${mode}-plan.png`) });
      // Failed first generation has manual Retry; reopening never spends another call.
      await freshSearch(); failNext = true; await openFresh();
      await dialog.getByRole('alert').waitFor();
      assert.equal(await composer.count(), 0);
      assert.equal(await dialog.getByRole('article').count(), 0);
      await close(); await open.click(); assert.equal(requests.length, 5);
      const retryFirst = page.waitForRequest('**/api/agent/chat');
      await page.getByRole('button', { name: 'Retry', exact: true }).click(); await retryFirst;
      assert.deepEqual(requests[4], requests[5]);
      const staleSession = requests[5].session_id;
      await freshSearch(); await openFresh();
      assert.notEqual(requests[6].session_id, staleSession);
      const staleResponse = page.waitForResponse(r => r.url().endsWith('/api/agent/chat') && r.request().postDataJSON().session_id === staleSession);
      releases[5](); await staleResponse;
      await dialog.getByRole('heading', { name: 'Your first days are taking shape' }).waitFor();
      assert.equal(await dialog.getByRole('heading', { name: 'Two easy days' }).count(), 0);
      releases[6]();
      await dialog.getByRole('heading', { name: 'Two easy days' }).waitFor();
      assert.equal(await composer.inputValue(), '');
      console.log('PASS', mode, 'one automatic first request, loading/no previews, pending reopen, discovery then voting, history/revisions, colored days, retries, fresh session and stale responses');
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
