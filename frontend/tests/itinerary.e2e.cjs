// UI/session integration: real catalog + ranking, deterministic chat responses.
// Run against a built frontend connected to FastAPI. No LLM calls are made here.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const URL = process.env.QA_BASE_URL || 'http://127.0.0.1:3142';
const OUT = process.env.QA_OUTPUT_DIR || '/tmp/tripworld-buddy-ui-qa';
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const browser = await chromium.launch();
  try {
    for (const mobile of [false, true]) {
      const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
      const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile });
      const page = await context.newPage();
      const requests = [];
      let initial;
      let release;
      let fail = false;
      await page.route('**/api/agent/chat', async route => {
        const req = route.request().postDataJSON();
        requests.push(req);
        if (fail) {
          fail = false;
          return route.fulfill({ status: 503, json: { detail: 'Simulated planner offline. Please retry.' } });
        }
        await new Promise(resolve => { release = resolve; });
        const ids = requests.length === 1 ? [0, 1, 2, 3] : [0, 2, 3, 4];
        const results = ids.map((i, n) => ({ ...initial.results[i], rank: n + 1 }));
        await route.fulfill({ json: {
          model_version: initial.model_version, results, accepted_context: `ui-test-token-${requests.length}`,
          added_place_ids: results.map(s => s.id).filter(id => !req.current_place_ids.includes(id)),
          removed_place_ids: req.current_place_ids.filter(id => !results.some(s => s.id === id)),
          update_summary: 'Your days are ready.', title: 'Two easy days', message: 'Your favorite stays, with a new place to explore.',
          stops: results.map((p, n) => ({ ...p, day: n < 2 ? 1 : 2, period: n % 2 ? 'Afternoon' : 'Morning', description: 'An AI-written suggestion based on this recommended place.' })),
        } });
      });
      // Fake tokens are intentional; accepted browsing is covered by backend tests.
      await page.route('**/api/recommendations', async route => {
        if (route.request().postDataJSON().accepted_context)
          return route.fulfill({ json: initial });
        const response = await route.fetch();
        initial = await response.json();
        return route.fulfill({ response });
      });
      await page.goto(URL);
      if (mobile) await page.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
      const find = page.getByRole('button', { name: 'Find places', exact: true });
      await find.click();
      const open = page.getByRole('button', { name: 'Build itinerary', exact: true });
      await open.waitFor();
      await open.click();
      const dialog = page.getByRole('dialog');
      const composer = page.getByRole('textbox', { name: 'Message your travel buddy' });
      const rate = (i, action) => page.getByRole('button', { name: `${action} ${initial.results[i].name}`, exact: true });
      const send = () => page.getByRole('button', { name: /^(Plan my days|Update plan)$/ });
      async function sendHeld() {
        const wait = page.waitForRequest('**/api/agent/chat');
        await send().click();
        await wait;
        await page.waitForFunction(() => document.querySelector('#planner-message')?.disabled);
      }
      await rate(0, 'Like').click();
      assert.equal(requests.length, 0);
      await page.getByRole('button', { name: 'Close itinerary', exact: true }).click();
      await open.click();
      assert.equal(await rate(0, 'Like').getAttribute('aria-pressed'), 'true');
      await composer.fill('Two relaxed days please');
      await sendHeld();
      assert(await rate(0, 'Like').isDisabled());
      assert.equal(requests.length, 1);
      release();
      await dialog.getByRole('heading', { name: 'Two easy days' }).waitFor();
      assert.equal(await composer.inputValue(), '');
      assert.equal(requests[0].message, 'Two relaxed days please');
      assert.equal(requests[0].feedback[0].vote, 'like');
      await rate(1, 'Dislike').click();
      await composer.fill('Swap this one, keep my favorite');
      await sendHeld();
      assert.equal(requests[1].history.length, 2);
      release();
      await dialog.getByText('New addition', { exact: true }).waitFor();
      assert.equal(await rate(0, 'Like').getAttribute('aria-pressed'), 'true');
      assert.equal(await dialog.getByRole('button', { name: `Like ${initial.results[1].name}`, exact: true }).count(), 0);
      fail = true;
      await composer.fill('Try another version');
      await send().click();
      await dialog.getByRole('alert').waitFor();
      assert.equal(await composer.inputValue(), 'Try another version');
      assert.equal(await dialog.getByRole('heading', { name: 'Two easy days' }).count(), 2);
      const retry = page.waitForRequest('**/api/agent/chat');
      await page.getByRole('button', { name: 'Retry', exact: true }).click();
      await retry;
      assert.deepEqual(requests[2], requests[3]);
      release();
      await page.getByRole('alert').waitFor({ state: 'hidden' });
      await composer.fill('An unsent message');
      const box = await dialog.boundingBox();
      const header = await dialog.getByRole('heading', { name: /Your .* travel buddy/ }).boundingBox();
      assert(header.y >= box.y, 'The dialog header must remain fixed while the conversation scrolls');
      assert(box.x >= 0 && box.y >= 0 && box.x + box.width <= viewport.width + 1 && box.y + box.height <= viewport.height + 1);
      assert.equal(await dialog.evaluate(el => el.scrollWidth > el.clientWidth), false);
      await page.screenshot({ path: path.join(OUT, mobile ? 'mobile.png' : 'desktop.png') });
      await page.getByRole('button', { name: 'Close itinerary', exact: true }).click();
      await page.getByRole('button', { name: 'Edit trip', exact: true }).click();
      await find.click();
      await open.click();
      assert.equal(await composer.inputValue(), '');
      assert.equal(await dialog.getByRole('heading', { name: 'Two easy days' }).count(), 0);
      assert.equal(requests.length, 4);
      await composer.fill('This response will arrive after a fresh search');
      await sendHeld();
      await page.getByRole('button', { name: 'Close itinerary', exact: true }).click();
      await page.getByRole('button', { name: 'Edit trip', exact: true }).click();
      await find.click();
      await open.click();
      const staleResponse = page.waitForResponse('**/api/agent/chat');
      release();
      await staleResponse;
      // The new session stays empty even when an older successful response arrives.
      await page.waitForFunction(() => !document.querySelector('#planner-message')?.disabled);
      assert.equal(await composer.inputValue(), '');
      assert.equal(await dialog.getByRole('heading', { name: 'Two easy days' }).count(), 0);
      console.log('PASS', mobile ? 'mobile' : 'desktop', 'staged votes, chat/history, favorites, additions, failure/retry, viewport containment, fresh-session reset, stale-response protection');
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
