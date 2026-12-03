// Deterministic fault-injection QA. All /api responses are mocked; no live model is exercised.
// QA_BASE_URL=http://127.0.0.1:3036 node tests/errors.e2e.cjs
// Set QA_RECORD_DIR to record the same desktop/mobile recovery scenarios.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.QA_BASE_URL || 'http://127.0.0.1:3036';
const output = process.env.QA_RECORD_DIR;
const destination = { id: 'Q35765', name: 'Kyoto', country: 'Japan' };
const place = { id: 'qa-coffee', name: 'Coffee House', tripworld_region_id: 'Q35765', lat: 35.01, lng: 135.77 };
const result = { ...place, id: 'qa-museum', name: 'Kyoto Museum', rank: 1, explanation: 'A museum for your trip.' };
const response = { results: [result], model_version: 'qa-fixture' };
const secret = 'PRIVATE provider error /tmp/secret-config';
const toast = (page, text) => page.locator('[data-toast]').filter({ hasText: text });
const button = (page, name) => page.getByRole('button', { name, exact: true });
const pause = page => output ? page.waitForTimeout(1500) : Promise.resolve();
(async () => {
  const browser = await chromium.launch({ ...(process.env.QA_CHROMIUM ? { executablePath: process.env.QA_CHROMIUM } : {}), headless: true, args: ['--no-sandbox'] });
  try {
    for (const mobile of [false, true]) {
      const label = mobile ? 'mobile' : 'desktop';
      const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
      const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile,
        ...(output ? { recordVideo: { dir: path.join(output, 'raw'), size: viewport } } : {}) });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      const counts = {};
      const failure = { sample: true, destinations: true, places: true, recommendations: true, feedback: true, pagination: true };
      let paging = false;
      await page.route('**/api/**', async route => {
        const url = new URL(route.request().url());
        const task = url.pathname.includes('home-regions') ? 'homes' : url.pathname.includes('destinations') ? 'destinations'
          : url.pathname.includes('places') ? 'places'
          : url.pathname.includes('agent/') ? 'feedback' : 'recommendations';
        counts[task] = (counts[task] || 0) + 1;
        let status = failure[task] ? 503 : 200;
        if (task === 'places' && failure.sample && url.searchParams.get('q') === 'coffee') status = 503;
        if (task === 'places' && paging && url.searchParams.get('offset') === '20') status = failure.pagination ? 503 : 200;
        let data;
        if (task === 'homes') { status = 200; data = { items: [{ id: 'Q84', name: 'London', country: 'UK' }], next_offset: null }; }
        else if (task === 'destinations') data = { items: url.searchParams.get('q') === 'nothing' ? [] : [destination], next_offset: null };
        else if (task === 'places') data = { items: paging
          ? Array.from({ length: 20 }, (_, i) => ({ ...place, id: `paged-${url.searchParams.get('offset')}-${i}`, name: `Cafe ${i}` })) : [place],
          next_offset: paging && url.searchParams.get('offset') === '0' ? 20 : null };
        else if (task === 'feedback') data = { ...response, accepted_context: 'qa-context', added_place_ids: [], removed_place_ids: [], update_summary: 'Preferences applied.', title: 'A day in Kyoto', message: 'A museum to explore.', stops: [{ ...result, day: 1, period: 'Morning', description: 'A museum to explore at your own pace.' }] };
        else data = response;
        await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(status === 200 ? data : { detail: secret }) });
      });
      await page.goto(base);
      if (output) await page.evaluate(() => {
        const label = document.createElement('div');
        label.textContent = 'ERROR RECOVERY DEMO · Simulated API failures';
        label.style.cssText = 'position:fixed;top:4px;right:4px;z-index:9999;background:#172e35;color:white;padding:5px 8px;border-radius:6px;font:11px system-ui;pointer-events:none';
        document.body.append(label);
      });
      await button(page, 'Try a sample trip').click();
      await toast(page, 'sample trip').waitFor();
      await pause(page);
      assert.equal(await toast(page, 'sample trip').count(), 1);
      await toast(page, 'sample trip').getByRole('button', { name: 'Dismiss notification' }).focus();
      await page.keyboard.press('Enter');
      assert.equal(await toast(page, 'sample trip').count(), 0);
      failure.sample = false;
      const dest = page.getByRole('combobox', { name: 'Destination', exact: true });
      await dest.fill('Kyoto');
      await toast(page, 'search destinations').waitFor();
      assert.equal(await toast(page, 'search destinations').count(), 1);
      assert.equal(await dest.inputValue(), 'Kyoto');
      await pause(page);
      failure.destinations = false;
      assert.equal(await page.getByText('No results', { exact: true }).count(), 1);
      assert.equal(await page.locator('[cmdk-root]').getByText('try again', { exact: false }).count(), 0);
      assert(await toast(page, 'search destinations').evaluate(el => el.classList.contains('bg-red-600') && getComputedStyle(el).color === 'rgb(255, 255, 255)'));
      if (output) await page.screenshot({ path: path.join(output, `${label}-red-toast.png`) });
      await button(toast(page, 'search destinations'), 'Retry').click();
      await page.getByRole('option').filter({ hasText: 'Kyoto' }).waitFor();
      await dest.fill('nothing');
      await page.getByText('No results', { exact: true }).waitFor();
      assert.equal(await toast(page, 'search destinations').count(), 0);
      await pause(page);
      await dest.fill('Kyoto');
      await page.getByRole('option').filter({ hasText: 'Kyoto' }).click();
      assert.equal(await toast(page, 'search destinations').count(), 0);
      const places = page.getByRole('combobox', { name: 'Search previously visited places' });
      await places.fill('coffee');
      await toast(page, 'search past places').waitFor();
      assert.equal(await places.inputValue(), 'coffee');
      await pause(page);
      failure.places = false;
      assert.equal(await page.getByText('No results', { exact: true }).count(), 1);
      await button(toast(page, 'search past places'), 'Retry').click();
      await page.getByRole('option').filter({ hasText: 'Coffee House' }).click();
      assert.equal(await toast(page, 'search past places').count(), 0);
      assert.equal(await page.getByRole('list', { name: 'Selected past places' }).locator('li').count(), 1);

      // A failed next page retains the already loaded results and the selected history.
      paging = true;
      await places.fill('cafes');
      await page.getByRole('option').filter({ hasText: 'Cafe 0' }).first().waitFor();
      await page.locator('[cmdk-list]').evaluate(el => {
        const viewport = el.closest('[data-slot="scroll-area-viewport"]');
        viewport.scrollTop = viewport.scrollHeight;
      });
      await toast(page, 'search past places').waitFor();
      assert.equal(await page.getByRole('option').count(), 20);
      assert.equal(await page.getByRole('list', { name: 'Selected past places' }).locator('li').count(), 1);
      failure.pagination = false;
      assert.equal(await page.getByText('No results', { exact: true }).count(), 0);
      await button(toast(page, 'search past places'), 'Retry').click();
      await page.waitForFunction(() => document.querySelectorAll('[cmdk-item]').length === 40);
      await places.fill('');
      await places.press('Escape');
      await page.getByRole('combobox', { name: 'Travel month' }).click();
      await page.getByRole('option', { name: 'June', exact: true }).click();
      await page.getByRole('combobox', { name: 'Travel month', exact: true }).evaluate(el => new Promise(resolve => {
        if (document.activeElement === el) return resolve();
        el.addEventListener('focus', resolve, { once: true });
      }));
      await page.getByRole('combobox', { name: 'Home region', exact: true }).fill('London');
      await page.getByRole('option').filter({ hasText: 'London' }).click();
      await button(page, 'Find places').click();
      await toast(page, 'load recommendations').waitFor();
      await pause(page);
      failure.recommendations = false;
      await button(page, 'Try again').click();
      await page.getByRole('list', { name: 'Ranked recommendations' }).getByText('Kyoto Museum').waitFor();
      assert.equal(await toast(page, 'load recommendations').count(), 0);

      // Failed viewport updates retain the previous recommendation cards.
      failure.recommendations = true;
      await button(page, 'Zoom in').waitFor({ state: 'visible' });
      await page.waitForFunction(() => !document.querySelector('button[aria-label="Zoom in"]').disabled);
      await button(page, 'Zoom in').click();
      await toast(page, 'load recommendations').waitFor();
      assert.equal(await page.getByRole('list', { name: 'Ranked recommendations' }).getByText('Kyoto Museum').count(), 1);
      await pause(page);
      failure.recommendations = false;
      await button(page, 'Try again').click();
      await page.waitForFunction(() => !document.querySelector('[data-toast]'));
      await button(page, 'Build itinerary').click();
      const dialog = page.getByRole('dialog');
      await dialog.getByRole('alert').waitFor();
      assert.equal(counts.feedback, 1, 'initial generation must not automatically retry');
      assert.equal(await dialog.getByRole('article').count(), 0);
      await pause(page);
      failure.feedback = false;
      await button(dialog, 'Retry').click();
      const like = button(dialog, 'Like Kyoto Museum');
      await like.waitFor();
      await like.click();
      failure.feedback = true;
      const before = counts.feedback;
      await button(dialog, 'Update plan').click();
      await dialog.getByRole('alert').waitFor();
      assert.equal(counts.feedback - before, 1, 'feedback must not automatically retry');
      assert.equal(await like.getAttribute('aria-pressed'), 'true');
      assert((await dialog.getByRole('alert').innerText()).includes('try again'));
      failure.feedback = false;
      await button(dialog, 'Retry').click();
      await dialog.getByText('Favorite kept', { exact: true }).waitFor();
      await pause(page);
      await button(dialog, 'Close itinerary').click();
      await context.setOffline(true);
      await toast(page, 'offline').waitFor();
      await pause(page);
      await context.setOffline(false);
      await page.waitForFunction(() => !document.querySelector('[data-toast]'));
      assert(!(await page.locator('body').innerText()).includes(secret));
      assert.deepEqual(errors, []);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      console.log(`PASS ${label}: sample, destination/place/pagination retry, recommendation retry, retained map results/votes, feedback recovery, offline recovery; no uncaught errors`);
      const video = page.video();
      await context.close();
      if (output) await video.saveAs(path.join(output, `${label}.webm`));
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
