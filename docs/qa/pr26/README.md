# PR #26 search QA — December 3, 2026

Tested application commit `42355a64461b973ef40c5a2131cb8f406bf483a8` as a local Next.js production build against **live** `https://tripworld-api.onrender.com`. API responses were not mocked. This is PR-branch verification, not verification of the currently deployed Vercel frontend. Desktop viewport: 1440×900. Mobile: 390×844 with touch/mobile emulation, not a physical device.

## Recordings

- [Desktop search and editing demo](desktop.mp4) — 2× playback.
- [Mobile search and editing demo](mobile.mp4) — 2× playback.
- [Desktop optional sample](desktop-sample.mp4) — normal playback.
- [Mobile optional sample](mobile-sample.mp4) — normal playback.

Search demos include the slow/failing queries described below. They demonstrate recovery by entering a working query afterward.

## Results

| Check | Desktop | Mobile |
|---|---|---|
| Empty form available without startup API requests | Pass | Pass |
| Kyoto, London, Boston destination searches | 200, selectable | 200, selectable |
| English Tokyo search and keyboard selection | Pass | Pass |
| Coffee, museum, sushi place searches | 200, selectable | 200, selectable |
| Japanese `東京` place search | 200; 9.79 s | 200; 5.05 s |
| Select/remove history, change destination | Pass | Pass |
| Find places enabled after valid selections | Pass | Pass |
| Rapid edits retain final search text | Pass | Pass |
| Coffee pagination from 20 to 40 options | 200, 40 options | 200, 40 options |
| Keyboard selection, clear, Escape | Pass | Pass |
| Optional sample loads real destination + two history places | Pass | Pass |
| Uncaught JavaScript errors / horizontal overflow | None | None |

The main search matrix exercised 16 input changes per viewport. It observed 30 search HTTP responses: 25 returned 200 and 5 returned 503. Repeated Kyoto searches reused the client cache; the raw runner's `waitForResponse` warnings for those repeats mean no new network response was emitted, not that the app failed. Kyoto remained selectable in both profiles. Additional sample and pagination/keyboard checks passed separately.

Successful main-matrix searches had median input-to-response times of 0.99 s desktop and 0.73 s mobile, including debounce. Maximum was 10.08 s. These are a small interaction sample, not throughput or capacity measurements.

## Findings to discuss

1. **Some place queries exceed the frontend proxy's 10-second timeout.** `Gold Course` and the nonexistent term `zzzznoresults999` returned 503 on both viewports. `Fish House` returned 503 on desktop but 200 after 10.08 s including debounce on mobile. Coffee worked afterward; the form remained usable. This is not a failure of the new empty startup, but it remains observable during manual searching.
2. **Incorrect destination alias data.** `Paris` returns `14th arrondissement of Paris`, country `Japan`, region ID `Q35765`, canonical name `Osaka`. Kyoto also legitimately resolves to that metro ID. This catalog result is misleading and needs separate investigation.
3. **Destination language coverage differs from place search.** Destination `東京` returns 200 with no matches, while `Tokyo` works. Place search for `東京` returns results. Documented as a catalog/search limitation rather than a crash.

The optional sample successfully selected Kyoto, `#Selfie Coffee` (George Town), and `3D Museum of Wonders` (Playa del Carmen) on both viewports. History places need not be in the destination region.

## Evidence and limits

- [Main matrix and network observations](results.json)
- [Live optional sample results](sample-results.json)
- [Pagination and keyboard results](pagination-results.json)

The first local run was excluded: Node needed `NODE_USE_ENV_PROXY=1` to use this environment's outbound network proxy. Verified recordings/results above used that setting with `MODEL_API_URL=https://tripworld-api.onrender.com`; no application source change was needed.

This was bounded interaction testing against representative queries, not an exhaustive check of every destination/place or a high-volume load test. Recommendation generation and Gemini feedback were outside this search-focused check. No application code changed during this QA pass.
