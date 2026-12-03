# TripWorld frontend

To start both services, run `npm run dev` from the repository root. See the [root startup instructions](../README.md#run-locally).

To run just Next.js, use Node.js 24 and run these commands from `frontend/`:

```sh
npm ci
cp -n .env.example .env.local
npm run dev
```

Open [localhost:3000](http://localhost:3000). Set `MODEL_API_URL` in `.env.local` to the origin of the FastAPI instance to use. The example points to port 8000 on your machine.

The planner opens with an empty form. **Try a sample trip** optionally fills it
from the real catalogs; loading or failing to load a sample never blocks editing.

On Vercel, use the `frontend` root directory and set server-only `MODEL_API_URL`
to the Render origin. `/api/ready` verifies trained-model availability; `/api/health`
checks HTTP liveness only. Browsing/catalog proxies allow 45 seconds for a Render
cold start. Explicit feedback keeps its 10-second budget and manual retry behavior.

## Itinerary preferences

Build itinerary opens the dialog. Like, Dislike and Undo are local edits; use
Generate itinerary (then Update itinerary) to apply them. Close and Back to
results preserve the session. Find places explicitly starts fresh. Map requests
reuse the backend's accepted context without additional Gemini calls.

## Checks and demo capture

For startup regression checks, start Next.js and run `npm run test:startup`.
These checks mock API responses and cover desktop/mobile startup without backend
requests, sample failures, and preserving edits during a delayed sample response.

Run `npm test`, `npx tsc --noEmit`, and `npm run build` here. For opt-in browser
integration checks, start Next.js and FastAPI first. Configure the matched
recommendation bundle, past-place database, `GEMINI_API_KEY`, and
`ITINERARY_SIGNING_KEY` on the backend. Then run:

```sh
QA_BASE_URL=http://127.0.0.1:3000 QA_OUTPUT_DIR=/tmp/itinerary-qa npm run test:e2e
```

This sends generation requests through both running services to the backend's
configured provider. The script intercepts explicitly labelled error and
response-delay cases. The checks use the seeded Kyoto trip and choose votes from
the current ranked results. `QA_MODE=edges`, `QA_MODE=offscreen`, or
`QA_MODE=demos` selects a subset. The default runs all checks and records desktop
and mobile demos. `QA_CHROMIUM` overrides the Chromium executable (default
`/usr/bin/chromium`). Install Playwright's FFmpeg helper with
`npx playwright install ffmpeg` before recording. Mobile checks use viewport and
touch emulation. Do not enable HTTP traces containing keys or accepted tokens.
