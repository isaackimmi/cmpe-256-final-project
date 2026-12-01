# Explicit generation and persistent feedback QA

The implementation was verified through the production Next.js app, its proxy, FastAPI, and real `gemini-3.5-flash-lite` calls. Search/recommendation candidates remain fixtures; model serving and SQLite integration are outside this stack.

## Recordings

- [Desktop generation/session demo](desktop-generation.mp4), about 31 seconds: pending votes, explicit generation, pan persistence, undo/update, unchanged editor round-trip.
- [Mobile generation/session demo](mobile-generation.mp4), about 29 seconds: pending votes, generation, undo/update, responsive controls, scrolling and dark mode.
- [Current desktop Pebble/loading demo](desktop-pebbles.mp4), about 18 seconds.
- [Current mobile Pebble/loading demo](mobile-pebbles.mp4), about 17 seconds.
- [Desktop screenshot](desktop.png), [mobile screenshot](mobile.png).

Generation/session recordings were captured at `c673abe`. The current marker/loading recordings show the exact UI/API source at `302ab9e`, with Pebbles, accepted-like hearts, a disabled spinner-only loading button, and no sliding progress line. Subsequent integration brought in updated architecture documentation and the latest main-branch ML work without changing that UI/API behavior. MP4s were decoded fully; sampled frames and screenshots were inspected. Footage contains only the app, without keys, headers, environment files or terminals.

Live provider calls are genuine. The Pebble recording harness briefly delayed browser delivery of actual responses by 1.8 seconds so the disabled loading state is visible; no delay was added to the app. Mobile is Chromium viewport/touch emulation, not physical-device testing. The generation clips show an earlier progress-line treatment; the current Pebble clips supersede it.

## Verification

- After incorporating latest `main`: **66 Python tests passed, 3 skipped, 9 subtests passed**. Existing skips require generated ML Gold data. [Output](backend-tests.txt).
- **8 frontend tests passed**, TypeScript passed, production Next.js build passed.
- Real UI checks cover no Gemini call on opening/voting/undo, explicit generation, map/sidebar/dialog ID and rank agreement, pending and accepted state, pan/zoom, dialog/editor reopening, reset on actual selection changes or fresh search, invisible votes, stale session/viewport responses, manual Retry, empty recovery and mobile layout.
- Error-path 503/409 responses were explicitly simulated in the browser. A subsequent Retry/Update used real Gemini. Response-order tests delayed actual results and confirmed stale results could not replace newer state.
- Marker checks cover selection, accepted-like badges, ranks, 44px targets, reduced motion, light/dark themes, native disabled loading state, reduced button opacity, and absence of the sliding line. [Assertions](pebbles-checks.json).
- One initial smoke call timed out with HTTP 504 / `httpx.ReadTimeout`; later explicit attempts and recorded workflows succeeded. No persistent authentication/quota blocker occurred.

[Sanitized backend trace](backend-trace.jsonl) records the real provider path, vote context, HTTP response, model version, weights, response IDs and usage. Keys, headers, provider signatures and accepted-token values are excluded. Startup records only key-presence booleans. A temporary instrumentation wrapper forwarded real requests unchanged; it supplied no fake Gemini output.

Generation requires server-only `GEMINI_API_KEY` and `ITINERARY_SIGNING_KEY` (at least 32 bytes). The Render Blueprint generates the signing secret for provisioning; existing deployments must configure it. All workers share the same stable key. Plain browsing needs neither key.

Nearby markers keep exact geographic coordinates and may overlap at low zoom; sidebar selection and zoom remain available. No clustering or geographic displacement was added.
