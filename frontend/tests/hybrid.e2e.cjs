// Live local integration checks. Ranking/catalog responses are never mocked.
// Conversational planning requires the configured LLM, including no-vote plans.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const URL = process.env.QA_BASE_URL || 'http://127.0.0.1:3029';
const OUT = process.env.QA_OUTPUT_DIR || '/tmp/hybrid-browser-qa';
const EXPECTED = process.env.QA_MODEL_VERSION;
fs.mkdirSync(OUT, { recursive: true });
const report = [];
function pass(label) {
  report.push(label);
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(report, null, 2));
  console.log('PASS', label);
}

(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/chromium',
    args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  try {
    for (const mobile of [false, true]) {
      const mode = mobile ? 'mobile' : 'desktop';
      const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
      const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile,
        recordVideo: { dir: path.join(OUT, 'raw'), size: viewport } });
      const page = await context.newPage();
      const checkpoint = async label => {
        pass(label);
        if (process.env.QA_RECORD_DEMO === '1') await page.waitForTimeout(1800);
      };
      const requests = [];
      page.on('request', request => {
        if (/\/api\/(recommendations|agent\/chat)$/.test(request.url()))
          requests.push({ url: request.url(), data: request.postDataJSON() });
      });
      const endpoint = name => response => response.url().endsWith('/api/' + name);
      const build = () => page.getByRole('button', { name: 'Build itinerary', exact: true });
      const edit = () => page.getByRole('button', { name: 'Edit trip', exact: true }).click();
      async function close() { await page.getByRole('button', { name: 'Close itinerary', exact: true }).click(); }
      async function open() { await build().click(); await page.getByRole('dialog').waitFor(); }
      async function find() {
        const pending = page.waitForResponse(endpoint('recommendations'));
        await page.getByRole('button', { name: 'Find places', exact: true }).click();
        const response = await pending;
        const body = await response.json();
        assert.equal(response.status(), 200, JSON.stringify(body));
        if (EXPECTED) assert.equal(body.model_version, EXPECTED);
        assert.equal(body.results.length, 10);
        await page.locator('[aria-label="Ranked recommendations"] strong').first().waitFor();
        return body;
      }
      await page.goto(URL);
      await page.getByRole("button", { name: "Try a sample trip", exact: true }).click();
      await page.getByRole('button', { name: 'Change home region: London', exact: true }).waitFor();
      assert.equal(await page.getByRole('combobox', { name: 'Travel month', exact: true }).innerText(), 'June');
      await find();
      assert.equal(requests.at(-1).data.dest_month, 6);
      assert.equal(requests.at(-1).data.home_region_id, 'Q84');
      await checkpoint(mode + ': selected month/home reach real inference');

      const pendingGeneration = page.waitForResponse(endpoint('agent/chat'), { timeout: 240000 });
      await open();
      const generated = await pendingGeneration;
      assert.equal(generated.status(), 200, await generated.text());
      const acceptedToken = (await generated.json()).accepted_context;
      const session = requests.at(-1).data.session_id;
      await close(); await open();
      await page.getByRole('button', { name: 'Update plan', exact: true }).waitFor();
      await close();
      if (!mobile) {
        const generations = requests.filter(r => r.url.endsWith('/api/agent/chat')).length;
        const refresh = page.waitForResponse(endpoint('recommendations'));
        await page.getByRole('button', { name: 'Zoom out', exact: true }).click();
        const refreshed = await refresh;
        assert.equal(refreshed.status(), 200, await refreshed.text());
        const browsing = refreshed.request().postDataJSON();
        assert.equal(browsing.session_id, session);
        assert.equal(browsing.accepted_context, acceptedToken);
        assert.equal(browsing.dest_month, 6);
        assert.equal(browsing.home_region_id, 'Q84');
        assert.equal(requests.filter(r => r.url.endsWith('/api/agent/chat')).length, generations);
        await checkpoint(mode + ': map browsing reuses context and inputs without generation');
      }
      await edit();
      await page.getByRole('button', { name: 'Change home region: London', exact: true }).click();
      const homeInput = page.getByRole('combobox', { name: 'Home region', exact: true });
      await homeInput.waitFor();
      assert.equal(await homeInput.evaluate(element => document.activeElement === element), true);
      await homeInput.fill('New York City');
      await page.getByRole('button', { name: 'Cancel home change', exact: true }).click();
      assert.equal(await page.getByRole('button', { name: 'Change home region: London', exact: true })
        .evaluate(element => document.activeElement === element), true);
      await page.getByRole('button', { name: 'Back to results', exact: true }).click();
      await open();
      await page.getByRole('button', { name: 'Update plan', exact: true }).waitFor();
      await close();
      await checkpoint(mode + ': unchanged editor and reopened dialog preserve generated session');

      await edit();
      await page.getByRole('combobox', { name: 'Travel month', exact: true }).click();
      await page.getByRole('option', { name: 'July', exact: true }).click();
      assert.equal(await page.getByRole('button', { name: 'Back to results', exact: true }).count(), 0);
      await find();
      assert.equal(requests.at(-1).data.dest_month, 7);
      assert.notEqual(requests.at(-1).data.session_id, session);
      assert.equal(requests.at(-1).data.accepted_context, undefined);
      await checkpoint(mode + ': month change starts a fresh session');

      await edit();
      await page.getByRole('button', { name: 'Change home region: London', exact: true }).click();
      await page.getByRole('combobox', { name: 'Home region', exact: true }).fill('New York City');
      await page.locator('[role="option"][data-value="Q60"]').click();
      await find();
      assert.equal(requests.at(-1).data.home_region_id, 'Q60');
      assert.equal(requests.at(-1).data.accepted_context, undefined);
      await checkpoint(mode + ': home change reaches inference in a fresh session');
      await edit();
      await page.getByRole('button', { name: 'Change home region: New York City', exact: true }).click();
      await page.getByRole('combobox', { name: 'Home region', exact: true }).fill('London');
      await page.locator('[role="option"][data-value="Q84"]').click();
      await page.getByRole('button', { name: 'Change destination: Kyoto', exact: true }).click();
      await page.getByRole('combobox', { name: 'Destination', exact: true }).fill('New York City');
      await page.locator('[role="option"][data-value="Q60"]').click();
      const parks = await find();
      await edit();
      const demoHistory = JSON.parse(fs.readFileSync(path.join(__dirname, '../../docs/demos/hybrid/history.json'), 'utf8'));
      for (const place of demoHistory.slice(0, 2))
        await page.getByRole('button', { name: 'Remove ' + place.name, exact: true }).click();
      for (const place of demoHistory.slice(2)) {
        await page.getByRole('combobox', { name: 'Search previously visited places', exact: true }).fill(place.name);
        await page.locator(`[role="option"][data-value="${place.id}"]`).click();
      }
      const culture = await find();
      assert.notDeepEqual(culture.results.map(place => place.id), parks.results.map(place => place.id));
      await checkpoint(mode + ': real park and museum histories produce different rankings');
      if (mobile) await page.getByRole('button', { name: 'Switch to dark mode', exact: true }).click();
      await open();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      await page.screenshot({ path: path.join(OUT, mode + '.png') });
      await close();
      await checkpoint(mode + ': dialog and form fit viewport');
      const video = await page.video().path();
      await context.close();
      fs.writeFileSync(path.join(OUT, mode + '.json'), JSON.stringify({ video, expected_model: EXPECTED,
        numerical_responses_mocked: false, planner_calls: 1, viewport }, null, 2));
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exit(1); });
