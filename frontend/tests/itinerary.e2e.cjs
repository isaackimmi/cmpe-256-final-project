// Opt-in integration QA against running Next.js/FastAPI services. Generation uses
// their configured provider; only explicitly labelled error/timing cases intercept traffic.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const OUT = process.env.QA_OUTPUT_DIR || '/tmp/tripworld-itinerary-qa';
const URL = process.env.QA_BASE_URL || 'http://127.0.0.1:3000';
const SAMPLE_HISTORY = ['foursquare:4d52bfb4e02754813108b8b6', 'foursquare:4b7ffcd1f964a520e94830e3'];
fs.mkdirSync(OUT, { recursive: true });
const reports = [];
const save = (label, details = {}) => {
  reports.push({ label, ...details });
  fs.writeFileSync(path.join(OUT, 'browser-results.json'), JSON.stringify(reports, null, 2));
  console.log('PASS', label, JSON.stringify(details));
};
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const rate = (p, name, vote) => p.getByRole('radiogroup', { name: `Rate ${name}`, exact: true }).getByRole('radio', { name: vote, exact: true });
const build = p => p.getByRole('button', { name: 'Build itinerary', exact: true });
const close = p => p.getByRole('button', { name: 'Close', exact: true }).click();
const sidebar = p => p.locator('[aria-label="Ranked recommendations"] strong');
const names = p => sidebar(p).allTextContents();
const shot = (p, name) => p.screenshot({ path: path.join(OUT, `${name}.png`) });
const endpoint = (r, name) => r.url().endsWith(`/api/${name}`);
async function open(p) { await build(p).click(); await p.getByRole('dialog').waitFor(); }
async function agree(p, data, label) {
  const expected = data.results.map(p => p.name);
  await p.waitForFunction(expected => JSON.stringify([...document.querySelectorAll('[aria-label="Ranked recommendations"] strong')].map(e => e.textContent)) === JSON.stringify(expected), expected);
  assert.deepEqual(await names(p), expected);
  const pins = await p.locator('button[aria-label^="Select "][aria-label$=" on map"]').evaluateAll(els => els.map(e => ({ name: e.getAttribute('aria-label').slice(7, -7), rank: Number(e.textContent) })).sort((a, b) => a.rank - b.rank));
  assert.deepEqual(pins, data.results.map(p => ({ name: p.name, rank: p.rank })));
  if (await p.getByRole('dialog').count()) assert.deepEqual(await p.getByRole('dialog').locator('ol li strong').allTextContents(), data.results.map(p => `${p.rank}. ${p.name}`));
  save(label, { ids: data.results.map(p => p.id), sidebarAndMapAgree: true });
}
async function generate(p, label, button = /^(Generate|Update) itinerary$/) {
  let wait = p.waitForResponse(r => endpoint(r, 'agent/feedback'));
  await p.getByRole('button', { name: button, exact: true }).click();
  let response = await wait;
  if (response.status() === 504) {
    save(`${label}: transient live timeout; one manual Retry`, { simulated: false });
    await p.getByRole('button', { name: 'Retry', exact: true }).waitFor();
    wait = p.waitForResponse(r => endpoint(r, 'agent/feedback'));
    await p.getByRole('button', { name: 'Retry', exact: true }).click();
    response = await wait;
  }
  const data = await response.json();
  assert.equal(response.status(), 200, JSON.stringify(data));
  assert.equal(typeof data.accepted_context, 'string');
  await agree(p, data, label);
  return data;
}
async function pan(p, dx = 15) {
  const wait = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.mouse.move(1120, 650); await p.mouse.down();
  await p.mouse.move(1120 + dx, 650, { steps: 12 }); await p.mouse.up();
  const response = await wait; assert.equal(response.status(), 200);
  const data = await response.json(); await agree(p, data, 'Viewport response rendered'); return data;
}
async function containment(p, label) {
  const layout = await p.getByRole('dialog').evaluate(dialog => {
    const box = dialog.getBoundingClientRect();
    const buttons = [...dialog.querySelectorAll('button')].filter(e => e.textContent?.startsWith('Undo') || /^(Close|Generate itinerary|Update itinerary)$/.test(e.textContent || ''));
    return { viewport: innerWidth, dialog: { left: box.left, right: box.right, top: box.top, bottom: box.bottom },
      buttons: buttons.map(e => { const b = e.getBoundingClientRect(); return { text: e.textContent, left: b.left, right: b.right, bottom: b.bottom }; }) };
  });
  assert(layout.dialog.left >= 0 && layout.dialog.right <= layout.viewport && layout.dialog.top >= 0);
  for (const button of layout.buttons) assert(button.left >= layout.dialog.left && button.right <= layout.dialog.right + 0.5, button.text);
  save(label, layout);
}
async function setup(browser, mobile = false, recording = false) {
  const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 };
  const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile,
    ...(recording ? { recordVideo: { dir: path.join(OUT, 'raw'), size: viewport } } : {}) });
  const p = await context.newPage(); const epoch = Date.now(); const feedback = [];
  p.on('request', r => { if (endpoint(r, 'agent/feedback')) { const payload = r.postDataJSON(); const { accepted_context, ...safe } = payload; feedback.push({ ...safe, accepted_context_present: !!accepted_context }); } });
  await p.goto(URL);
  const initial = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.getByRole('button', { name: 'Find places', exact: true }).click();
  const response = await initial;
  const payload = response.request().postDataJSON();
  assert.equal(payload.tripworld_region_id, 'Q35765');
  assert.deepEqual(payload.visited_place_ids, SAMPLE_HISTORY);
  const data = await response.json();
  assert.equal(response.status(), 200, JSON.stringify(data));
  assert.notEqual(data.model_version, 'stub-v1');
  assert.equal(data.results.length, 10);
  assert(data.results.every(place => place.tripworld_region_id === 'Q35765'));
  await build(p).waitFor();
  await p.waitForFunction(() => !document.querySelector('button[aria-label="Zoom in"]')?.disabled, null, { timeout: 60000 });
  await p.waitForFunction(() => [...document.querySelectorAll('button')].some(e => e.textContent?.includes('Build itinerary') && !e.disabled));
  await pause(900);
  await agree(p, data, 'Real initial ranking rendered');
  return { p, context, feedback, epoch, initial: data.results };
}
async function edges(browser) {
  const { p, context, feedback, initial } = await setup(browser);
  const [disliked, liked] = initial;
  await open(p);
  await rate(p, liked.name, 'Like').click(); await rate(p, disliked.name, 'Dislike').click();
  await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).click();
  await rate(p, disliked.name, 'Dislike').click();
  assert.equal(feedback.length, 0); assert.deepEqual(await names(p), initial.map(place => place.name));
  await close(p); await open(p); assert.equal(feedback.length, 0);
  assert.equal(await rate(p, disliked.name, 'Dislike').getAttribute('aria-checked'), 'true');
  save('Opening/voting/undo/closing/reopening are local and preserve pending preferences');

  // Hold the request before forwarding it, so pending UI behavior is deterministic.
  let release; const gate = new Promise(r => release = r); let entered; const held = new Promise(r => entered = r);
  await p.route('**/api/agent/feedback', async route => { entered(); await gate; await route.continue(); });
  const response = p.waitForResponse(r => endpoint(r, 'agent/feedback'));
  await p.getByRole('button', { name: 'Generate itinerary', exact: true }).dblclick({ delay: 15 }); await held;
  assert.equal(feedback.length, 1);
  await p.waitForFunction(() => document.querySelectorAll('[role="radiogroup"] [role="radio"]:disabled').length > 0);
  assert(await rate(p, liked.name, 'Like').isDisabled());
  await rate(p, liked.name, 'Like').evaluate(el => el.click()); assert.equal(feedback.length, 1);
  release(); let r = await response;
  if (r.status() === 504) { await p.unroute('**/api/agent/feedback'); await p.getByRole('button', {name:'Retry',exact:true}).waitFor(); r = null; }
  let data;
  if (r) { assert.equal(r.status(), 200); data = await r.json(); await agree(p, data, 'Explicit generation accepted once'); }
  else data = await generate(p, 'Explicit generation after manual Retry', 'Retry');
  await p.unroute('**/api/agent/feedback');
  save('Rapid Generate clicks and votes while pending send one request', { simulatedTiming: true });
  assert(!data.results.some(p => p.id === disliked.id)); assert.equal(data.results[1].id, liked.id);

  // Failure is explicitly simulated; retry is a live generation request.
  const extra = data.results.find(place => place.id !== liked.id);
  await rate(p, extra.name, 'Dislike').click(); const acceptedNames = await names(p); const before = feedback.length;
  await p.route('**/api/agent/feedback', route => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Simulated QA generation failure. Please retry.' }) }), { times: 1 });
  const failed = p.waitForResponse(r => endpoint(r, 'agent/feedback'));
  await p.getByRole('button', { name: 'Update itinerary', exact: true }).click(); assert.equal((await failed).status(), 503);
  await p.getByRole('button', { name: 'Retry', exact: true }).waitFor(); await pause(600);
  assert.deepEqual(await names(p), acceptedNames); assert.equal(feedback.length, before + 1);
  assert.equal(await rate(p, extra.name, 'Dislike').getAttribute('aria-checked'), 'true');
  await shot(p, 'simulated-failure-retains-pending'); save('Simulated failed generation retains accepted results and pending edits; no automatic retry');
  data = await generate(p, 'Manual Retry applies returned feedback', 'Retry');

  // Arrow focus is asynchronous in Radix; allow its scheduled focus movement.
  const like = rate(p, liked.name, 'Like'); await like.focus(); await p.keyboard.press('ArrowRight'); await pause(100);
  assert(await rate(p, liked.name, 'Dislike').evaluate(e => e === document.activeElement));
  await p.keyboard.press('ArrowLeft'); await pause(100); assert(await like.evaluate(e => e === document.activeElement));
  for (let i = 0; i < 18; i++) { await p.keyboard.press('Tab'); assert(await p.getByRole('dialog').evaluate(e => e.contains(document.activeElement))); }
  await p.keyboard.press('Escape'); await p.waitForFunction(() => document.activeElement?.textContent?.includes('Build itinerary'));
  const callCount = feedback.length; data = await pan(p); assert(!data.results.some(p => p.id === disliked.id || p.id === extra.id));
  assert.equal(feedback.length, callCount); await open(p); assert(await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).count());
  await close(p); await p.getByRole('button', { name: 'Edit trip', exact: true }).click(); await p.getByRole('button', { name: 'Back to results', exact: true }).click(); await open(p);
  assert(await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).count()); assert.equal(feedback.length, callCount);
  save('Pan, keyboard focus restoration and unchanged editor preserve accepted preferences without Gemini');

  // Real scope changes clear state immediately; fresh search creates a new ID.
  await close(p); await p.getByRole('button', { name: 'Edit trip', exact: true }).click();
  await p.getByRole('button', { name: 'Remove Kensington Gardens', exact: true }).click(); assert.equal(await p.getByRole('button', { name: 'Back to results', exact: true }).count(), 0);
  await p.getByRole('button', { name: 'Find places', exact: true }).click(); await open(p);
  assert.equal(await p.getByRole('radio', { checked: true }).count(), 0); assert.equal(await p.getByRole('button', { name: /^Undo / }).count(), 0);
  assert(await p.getByRole('button', { name: 'Generate itinerary', exact: true }).count());
  save('Changing visited IDs clears session and pending/accepted votes');

  // An old generation response is genuinely produced, then browser delivery is held.
  const newTop = await p.getByRole('dialog').locator('ol li strong').first().innerText();
  await rate(p, newTop.replace(/^1\. /, ''), 'Dislike').click();
  let oldRelease; const oldGate = new Promise(r => oldRelease = r); let oldEntered; const oldHeld = new Promise(r => oldEntered = r);
  await p.route('**/api/agent/feedback', async route => { const response = await route.fetch(); assert.equal(response.status(), 200); oldEntered(); await oldGate; await route.fulfill({ response }); });
  await p.getByRole('button', { name: 'Generate itinerary', exact: true }).click(); await oldHeld;
  await close(p); await p.getByRole('button', { name: 'Edit trip', exact: true }).click(); await p.getByRole('button', { name: 'Find places', exact: true }).click(); await open(p);
  oldRelease(); await pause(500); assert.equal(await p.getByRole('dialog').locator('ol li').count(), initial.length); assert.equal(await p.getByRole('radio', { checked: true }).count(), 0);
  await p.unroute('**/api/agent/feedback'); save('Fresh search clears state and late old-session generation is ignored', { simulatedResponseDelay: true });

  // Hold an older viewport; restore a cached full viewport before delivery.
  await close(p); let viewportRelease; const viewportGate = new Promise(r => viewportRelease = r); let viewportEntered; const viewportHeld = new Promise(r => viewportEntered = r);
  await p.route('**/api/recommendations', async route => {
    const response = await route.fetch();
    assert.equal(response.status(), 200);
    if (!route.request().postDataJSON().bounds) return route.fulfill({ response });
    viewportEntered(); await viewportGate; await route.fulfill({ response }).catch(() => {});
  });
  await p.mouse.move(1120, 650); await p.mouse.down(); await p.mouse.move(20, 650, { steps: 20 }); await p.mouse.up(); await viewportHeld;
  await p.getByRole('button', { name: 'Search whole destination', exact: true }).click();
  await p.waitForFunction(expected => document.querySelectorAll('[aria-label="Ranked recommendations"] strong').length === expected, initial.length);
  const restoredNames = await names(p);
  viewportRelease(); await pause(700); assert.deepEqual(await names(p), restoredNames);
  await p.unroute('**/api/recommendations');
  save('Older viewport response cannot replace newer full viewport', { simulatedResponseDelay: true });
  await context.close();

  // Ten visible dislikes use replacements from the larger real-model pool.
  const second = await setup(browser); const q = second.p; await open(q);
  for (const place of second.initial) await rate(q, place.name, 'Dislike').click();
  assert.equal(second.feedback.length, 0);
  data = await generate(q, 'Disliking ten places fills the list from the larger pool');
  assert.equal(data.results.length, 10);
  const originalIds = new Set(second.initial.map(place => place.id));
  assert(data.results.every(place => !originalIds.has(place.id)));
  const replacementCalls = second.feedback.length;
  const restore = second.initial[0];
  await q.getByRole('button', { name: `Undo dislike for ${restore.name}`, exact: true }).click();
  assert.equal(second.feedback.length, replacementCalls);
  data = await generate(q, 'Explicit update after undo restores the original leader');
  assert(data.results.some(place => place.id === restore.id));
  const recoveredCalls = second.feedback.length; await close(q); await pan(q); assert.equal(second.feedback.length, recoveredCalls); await second.context.close();
}
async function offscreen(browser) {
  const { p, context, feedback, initial } = await setup(browser); await open(p);
  const [disliked, liked] = initial;
  await rate(p, liked.name, 'Like').click(); await rate(p, disliked.name, 'Dislike').click(); await close(p);
  let data = await pan(p, -1100);
  if (data.results.length) data = await pan(p, -1100);
  assert.equal(data.results.length, 0); assert.equal(feedback.length, 0);
  await open(p); assert(await p.getByRole('button', { name: `Undo like for ${liked.name}`, exact: true }).count());
  assert(await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).count());
  data = await generate(p, 'Generation validates and accepts votes outside empty viewport'); await close(p);
  assert.equal(data.results.length, 0);
  const calls = feedback.length; const response = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.getByRole('button', { name: 'Search whole destination', exact: true }).click();
  const restored = await (await response).json(); await agree(p, restored, 'Whole destination reuses accepted offscreen votes');
  assert(!restored.results.some(p => p.id === disliked.id)); assert(restored.results.some(p => p.id === liked.id)); assert.equal(feedback.length, calls);
  // Simulate browse-side 409 UX; actual expiry renewal is covered by backend tests.
  await p.route('**/api/recommendations', route => route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: 'Your itinerary context expired. Open Build itinerary and update it again.' }) }), { times: 1 });
  const expiry = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.getByRole('button', { name: 'Zoom out', exact: true }).click(); assert.equal((await expiry).status(), 409);
  await p.getByRole('alert').filter({ hasText: 'context expired' }).waitFor(); assert.deepEqual(await names(p), restored.results.map(p => p.name));
  await open(p); assert(await p.getByRole('button', { name: 'Update itinerary', exact: true }).isEnabled());
  await generate(p, 'Explicit update recovers from simulated context-expiry error'); await close(p);
  save('Context-expiry error is visible and preserves accepted results', { simulatedBrowse409: true });
  const beforeRetry = feedback.length;
  const beforeFailure = await names(p);
  await p.route('**/api/recommendations', route => route.fulfill({
    status: 422, contentType: 'application/json', body: JSON.stringify({ detail: 'Simulated viewport error.' }),
  }), { times: 1 });
  const rejected = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.getByRole('button', { name: 'Zoom out', exact: true }).click();
  assert.equal((await rejected).status(), 422);
  await p.getByRole('alert').filter({ hasText: 'Showing the last available places' }).waitFor();
  assert.deepEqual(await names(p), beforeFailure);
  const retried = p.waitForResponse(r => endpoint(r, 'recommendations'));
  await p.getByRole('button', { name: 'Try again', exact: true }).click();
  const retryResponse = await retried;
  assert.equal(retryResponse.status(), 200);
  await agree(p, await retryResponse.json(), 'Manual viewport retry reuses accepted feedback');
  assert.equal(feedback.length, beforeRetry);
  await p.getByRole('button', { name: 'Edit trip', exact: true }).click();
  await p.getByRole('button', { name: 'Change destination: Kyoto', exact: true }).click();
  await p.getByRole('combobox', { name: 'Destination', exact: true }).fill('Kyoto');
  await p.getByRole('option').filter({ hasText: 'Kyoto' }).click();
  assert(await p.getByRole('button', { name: 'Back to results', exact: true }).count());
  await p.getByRole('button', { name: 'Back to results', exact: true }).click(); await open(p);
  assert(await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).count()); await close(p);
  await p.getByRole('button', { name: 'Edit trip', exact: true }).click(); await p.getByRole('button', { name: 'Change destination: Kyoto', exact: true }).click();
  await p.getByRole('combobox', { name: 'Destination', exact: true }).fill('London'); await p.getByRole('option', { name: 'London United Kingdom', exact: true }).click();
  assert.equal(await p.getByRole('button', { name: 'Back to results', exact: true }).count(), 0);
  await p.getByRole('button', { name: 'Find places', exact: true }).click(); await open(p);
  assert.equal(await p.getByRole('radio', { checked: true }).count(), 0); assert.equal(await p.getByRole('button', { name: /^Undo / }).count(), 0);
  save('Equivalent destination selection preserves session; changed destination clears it');
  await context.close();
}
async function preGenerationRace(browser) {
  const { p, context, feedback, initial } = await setup(browser);
  const disliked = initial[0];
  await open(p);
  await rate(p, disliked.name, 'Dislike').click();
  await close(p);

  let release;
  const gate = new Promise(resolve => release = resolve);
  let arrived;
  const held = new Promise(resolve => arrived = resolve);
  await p.route('**/api/recommendations', async route => {
    const request = route.request().postDataJSON();
    const response = await route.fetch();
    if (request.accepted_context || !request.bounds) return route.fulfill({ response });
    arrived(await response.json());
    await gate;
    await route.fulfill({ response }).catch(() => {});
  });
  await p.getByRole('button', { name: 'Zoom out', exact: true }).click();
  const older = await held;
  assert(older.results.some(place => place.id === disliked.id));
  await p.getByRole('button', { name: 'Search whole destination', exact: true }).click();
  await open(p);
  assert.deepEqual(await names(p), initial.map(place => place.name));
  const generated = await generate(p, 'Generation supersedes a held unadjusted viewport');
  assert(!generated.results.some(place => place.id === disliked.id));
  release();
  await pause(500);
  assert.deepEqual(await names(p), generated.results.map(place => place.name));
  assert.equal(feedback.length, 1);
  save('Pre-generation viewport cannot overwrite accepted feedback', { simulatedResponseDelay: true });
  await context.close();
}
async function demo(browser, mobile) {
  const mode = mobile ? 'mobile' : 'desktop'; const { p, context, feedback, epoch, initial } = await setup(browser, mobile, true);
  const [disliked, liked] = initial;
  const start = (Date.now() - epoch) / 1000; await shot(p, `${mode}-starting`); await pause(2300); await open(p); await pause(1500);
  await rate(p, liked.name, 'Like').click(); await pause(1200); await rate(p, disliked.name, 'Dislike').click(); await pause(1700);
  assert.equal(feedback.length, 0); assert.equal((await names(p)).length, initial.length); await shot(p, `${mode}-pending`);
  if (mobile) { await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).scrollIntoViewIfNeeded(); await containment(p, 'Mobile long Undo label and footer stay within dialog'); await pause(1400); }
  let data = await generate(p, `${mode}: explicit Generate`); await pause(2200); await shot(p, `${mode}-generated`); await close(p); await pause(1500);
  if (!mobile) {
    const count = feedback.length; data = await pan(p);
    assert.equal(feedback.length, count); assert(!data.results.some(p => p.id === disliked.id));
    await pause(2500); await shot(p, 'desktop-after-pan');
    await p.getByRole('button', { name: 'Search whole destination', exact: true }).click();
  }
  await open(p); await pause(1500); await p.getByRole('button', { name: `Undo dislike for ${disliked.name}`, exact: true }).click(); await pause(1700);
  assert(!data.results.some(p => p.id === disliked.id)); await shot(p, `${mode}-undo-pending`);
  data = await generate(p, `${mode}: explicit Update after undo`); assert(data.results.some(p => p.id === disliked.id)); await pause(2200);
  await close(p); await shot(p, `${mode}-updated`); await pause(2100);
  await p.getByRole('button', { name: 'Edit trip', exact: true }).click(); await pause(1400); await p.getByRole('button', { name: 'Back to results', exact: true }).click(); await pause(1000);
  if (mobile) {
    await p.getByRole('button', { name: 'Switch to dark mode', exact: true }).click(); await open(p);
    const scroll = p.getByRole('dialog').locator('[data-radix-scroll-area-viewport]'); await scroll.evaluate(e => e.scrollTo(0, e.scrollHeight)); await pause(1200);
    const metrics = await scroll.evaluate(e => ({ content: e.scrollHeight, height: e.clientHeight, top: e.scrollTop })); assert(metrics.top > 0);
    await containment(p, 'Mobile dark mode scroll and footer containment'); await shot(p, 'mobile-dark-scroll'); await pause(1800); await close(p);
  } else { await open(p); assert.equal(await rate(p, liked.name, 'Like').getAttribute('aria-checked'), 'true'); await pause(1600); await close(p); }
  const end = (Date.now() - epoch) / 1000; const raw = await p.video().path(); await context.close();
  fs.writeFileSync(path.join(OUT, `${mode}-recording.json`), JSON.stringify({ raw, start, end }, null, 2));
  save(`${mode} demo recorded`, { feedbackRequests: feedback, duration: end - start });
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.QA_CHROMIUM || '/usr/bin/chromium', args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  try {
    if (process.env.QA_MODE === 'offscreen') await offscreen(browser);
    else if (process.env.QA_MODE !== 'demos') { await edges(browser); await offscreen(browser); await preGenerationRace(browser); }
    if (!['edges', 'offscreen'].includes(process.env.QA_MODE)) { await demo(browser, false); await demo(browser, true); }
  } catch (error) {
    fs.writeFileSync(path.join(OUT, 'browser-failure.txt'), error.stack); console.error(error); process.exitCode = 1;
  } finally { await browser.close(); }
})();
