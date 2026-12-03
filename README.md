# cmpe-256-final-project

## Dataset

[TripWorld by CRUISEResearchGroup on Hugging Face](https://huggingface.co/datasets/CRUISEResearchGroup/TripWorld)

## Project layout

| Directory | Purpose |
| --- | --- |
| `frontend/` | Next.js map planner and server-side API routes |
| `backend/` | FastAPI service deployed on Render |
| `backend/artifacts/` | Place for future model exports and matching serving files |
| `notebooks/` | [Starter KDD notebook](notebooks/tripworld_kdd.ipynb) for Google Colab |
| `reports/` | Project report, figures, and experiment results |

## Run locally

From the repository root on macOS or Linux, with Python 3.12, Node.js 24 and npm installed, run:

```sh
npm run dev
```

This installs the dependencies on first use, starts FastAPI and Next.js with reload, and connects them. Press Ctrl+C to stop both. The launcher checks the dependency files on subsequent runs. Use `PORT` to change the web port or `BACKEND_PORT` to change the API port.

Setup also downloads and verifies the versioned past-place search database on
first use (about 68 MiB compressed, 149 MiB installed). The same installation
runs during Render builds; no manual database upload is required. See the
[past-place setup](backend/README.md#past-place-search) for custom catalogs.

Open [the app](http://localhost:3000) or [the frontend-to-backend health check](http://localhost:3000/api/health). A healthy response is `{"status":"ok"}`.

For a single service, see the [frontend instructions](frontend/README.md) or [backend instructions](backend/README.md).

### Try the local planner

Destination search is ready from the bundled database. Past-place search requires
the separate cleaned-POI database described in the backend setup. The example
trip selects Kyoto and two real past places from that database. If it cannot
load, choose **Start an empty trip** to browse destinations. Configure a matched
serving bundle to enable recommendations. Choose a row or pin to highlight a
result, and pan or zoom to narrow the list to places in view. [Serving setup](backend/README.md#model-serving)

Set `NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN` in `frontend/.env.local` to use the
Mapbox street and dark basemaps. Without a token the local map uses MapLibre
with the supplied day/night street maps for Kyoto and London and a world outline
elsewhere. This preview supports pins, panning and zoom without a tile service. Both modes send viewport bounds to FastAPI.

## Deploy

1. Provision the approved model bundle as described in the [backend setup](backend/README.md#model-serving), then create/sync a Render **Blueprint** from this repository. The root `render.yaml` installs the search and configured model bundles. `/ready` must return 200 with the trained model version before the deployment is ready; `/health` only confirms that HTTP is running. Check memory capacity before enabling model serving.
2. In Vercel, import the same repository as a Next.js project. Set **Root Directory** to `frontend`, use Node.js 24, and keep the framework build defaults.
3. Set the Vercel environment variable `MODEL_API_URL` to the Render service's HTTPS origin. Set `NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN` to a public Mapbox token restricted to your site origins. Set these variables before building the frontend.
4. Open `/api/health` and `/api/ready` on the Vercel URL. Both should succeed; the latter must identify the expected trained model. Then test a real recommendation request through the UI.

See the [Render Blueprint reference](https://render.com/docs/blueprint-spec) and [Vercel monorepo guide](https://vercel.com/docs/monorepos).

### Current API contract

Destination search uses the bundled SQLite catalog of 1,165 TripWorld regions.
Past-place search uses a generated catalog from cleaned TripWorld POIs; see the
[backend setup](backend/README.md#past-place-search). An empty query lists the relevant catalog. Both accept
`q`, `limit` (default 20, maximum 100), and `offset` (default 0).

- `GET /places/search` searches past places across regions.
- `GET /destinations/search` searches real destination names, metro aliases, and country context.

Both return `items` and `next_offset` (null on the last page). In the frontend,
the search hooks use TanStack Query's `useInfiniteQuery` to request the first
page after typing settles and pass the returned offset for each subsequent page.

`POST /recommendations` accepts a destination, past places, and optional map
bounds. Example body:

```json
{"tripworld_region_id":"Q35765","visited_place_ids":["foursquare:4d52bfb4e02754813108b8b6","foursquare:4b7ffcd1f964a520e94830e3"],"dest_month":6,"home_region_id":"Q84"}
```

Kyoto searches return `Q35765`, the canonical Osaka (Keihanshin) region, with
`name: "Kyoto"`, `canonical_name: "Osaka"`, and the matched alias/metro label.
The picker shows that broader recommendation area. Canonical and alias searches
return the same real region ID.

Recommendations return up to ten places and the active scoring source's
`model_version`. The request needs at least one known POI ID. Unknown IDs return
422. A missing model bundle or a known destination without model coverage returns
503. For viewport searches, add a `bounds` object with numeric `west`, `south`,
`east`, and `north` fields. Bounds narrow the selected destination.

**Build itinerary** opens a conversational travel buddy and automatically prepares
a first plan. Read about each place, then send a note and staged likes/dislikes
to `POST /agent/chat` to refine up to seven days with grounded place
cards, preserved favorites and marked additions. Browsing reuses the signed plan
without another LLM call. The vote-only `POST /agent/feedback` API remains available;
see the [agent contract](docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md#conversational-planner).

### Frontend file naming

Use PascalCase for React component files (`MapView.tsx`) and camelCase for
hook files (`useSearch.ts`). Next.js route entry files follow its prescribed
names, including `page.tsx`, `layout.tsx`, and `route.ts`.

### Destination catalog artifact

The validated 416 KiB database is tracked at
`backend/artifacts/tripworld_destinations.sqlite`, with a small checksum manifest
and the required upstream provenance ZIP alongside it. Render's existing Git
deployment includes the artifact; no export tools or raw-data downloads are
needed at startup. See the [backend instructions](backend/README.md#destination-catalog)
for response fields, runtime tests, and source-data limitations.


### Continuous integration and deployment readiness

GitHub Actions runs the Python contract suite (including agent and model-installer
checks), frontend unit tests and production build, and deterministic browser
checks for startup, errors and the chat/refinement flow. CI browser replies use
explicit synthetic fixtures; they do not verify hosted model assets or LLM access.

Render additionally needs `TRIPWORLD_MODEL_BUNDLE_URL` and
`TRIPWORLD_MODEL_BUNDLE_SHA256` for a compatible model release. Its build now fails
early when they are absent. The downloaded place-search database is a separate
artifact. See [model serving](backend/README.md#model-serving) for the remaining
service configuration and readiness verification.
