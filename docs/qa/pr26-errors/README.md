# PR #26: error recovery demos

Recorded from application commit `70ec84a`, running a local Next.js production
build, at 1440×900 (desktop) and 390×844 (mobile/touch emulation).

- [Desktop recovery demo](desktop.mp4)
- [Mobile recovery demo](mobile.mp4)

These are **fault-injection demos**: Playwright mocks every `/api/` response,
including successful responses and recommendation results. The on-screen badge
identifies the simulation. They do not demonstrate live model inference or
verify a Vercel/Render deployment. Videos play at normal speed.

Each recording exercises:

1. Optional sample failure and keyboard dismissal of its toast.
2. Failed destination and past-place searches, followed by successful inline retries.
3. Failed search pagination retaining loaded options and selected past places.
4. Failed recommendations, successful retry, and a failed map-area update retaining results.
5. Failed feedback preserving the pending Like vote; explicit Retry succeeds.
6. Offline notification and recovery after reconnecting.

Assertions also check that repeated failures produce one toast per operation,
successful retries clear the relevant toast, feedback is not retried automatically,
provider details do not reach the UI, no uncaught page errors occur, and the page
has no horizontal overflow.

Run against a local production server:

```sh
cd frontend
npm run build
npm run start -- --hostname 127.0.0.1 --port 3036
# In another terminal:
QA_BASE_URL=http://127.0.0.1:3036 npm run test:errors
# Optional recording:
QA_BASE_URL=http://127.0.0.1:3036 QA_RECORD_DIR=/tmp/pr26-error-demos npm run test:errors
```

Additional validation: all 9 frontend unit tests, TypeScript, production build,
and the existing startup regression suite passed. The map failure notification
and unexpected-render-error boundary were type/build checked; these videos do
not inject those failures. The earlier live-search findings in the PR description
remain separate backend/catalog work.
