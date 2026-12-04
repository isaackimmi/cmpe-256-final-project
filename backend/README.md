# TripWorld backend

To start both services, run `npm run dev` from the repository root. See the [root startup instructions](../README.md#run-locally).

To run just FastAPI, use Python 3.12 and run these commands from `backend/`:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn --app-dir .. backend.main:app --reload
```

Open [the API docs](http://127.0.0.1:8000/docs) to try an endpoint, or [the health endpoint](http://127.0.0.1:8000/health) to check the service.

## Past-place search

`npm run dev` and the Render build install the versioned past-place database
automatically. The compressed release is downloaded once, checked against the
SHA-256 hashes and sizes in `artifacts/places.manifest.json`, and extracted to
`data/backend/places.sqlite`. A matching cached database needs no download.
The database installer uses Python's standard library and the pinned manifest.
Download/validation failures stop setup without replacing the previous database.

For backend-only setup, run from the repository root:

```sh
python -m backend.install_place_catalog
```

To build your own catalog from `data/gold/pois_clean.parquet`, use the ML
environment from the repository root:

```sh
python -m pip install duckdb
python -m backend.place_catalog build
```

Rebuild after changing the cleaned POIs. For an operator-managed database, set
`TRIPWORLD_PLACES_DB` to its path before running setup and starting the backend.
The installer preserves that file and fails clearly if it is missing. It does
not replace custom databases with the pinned release.

The pinned release uses the merged cleaning/export rules and original Unicode
names. When a model bundle is configured, startup compares its cleaned POI
projection with this database so autocomplete and scoring share IDs and place
metadata. [Release/build details](artifacts/PLACES.md)

## Model serving

The local hybrid planner now supplies `dest_month` (integer 1–12) and
`home_region_id` (canonical catalog ID). They reach both recommendation and
feedback inference unchanged. For a hybrid bundle, additionally configure
`TRIPWORLD_HYBRID_MANIFEST`; see the [local hybrid runbook](../docs/LOCAL_HYBRID.md).
Use `/home-regions/search` for home IDs: it preserves destination aliases and
adds model POI regions that are not travel destinations. With no loaded model,
the endpoint still serves the bundled destination catalog.
Version-2 deployment bundles support the hybrid path, including the exact frozen
Two-Tower checkpoint, normalized embeddings, ID map, long-tail settings and
matching place-search catalog. Older four-file popularity releases still install.
When using an installed bundle, hybrid and place-catalog paths are discovered
automatically; no absolute laptop paths belong in Render's environment.

The Render build requires a versioned model archive before startup; local setup
keeps model installation optional so catalog-only development remains available. Set **both** `TRIPWORLD_MODEL_BUNDLE_URL` (an HTTPS download URL) and
`TRIPWORLD_MODEL_BUNDLE_SHA256` (the independently verified archive checksum).
These are deployment settings, not Gemini credentials. The archive is downloaded,
verified, safely staged, and selected atomically under `data/model-serving/current`.
A matching cached release works offline. An invalid archive preserves the prior
release. Downloads do not train or silently replace a model with sample scores.
Both the compressed download and total extracted files are limited to 2 GiB.

Package an existing, trusted run using its matching feature snapshot:

```sh
python -m backend.package_model_bundle --run-dir /path/to/run \
  --gold-dir /path/to/gold --output /path/to/model-bundle.tar.gz
```

For the current hybrid model, also pass its frozen retrieval manifest and matching
place-search database:

```sh
python -m backend.package_model_bundle --run-dir /path/to/runs/new_v2b \
  --gold-dir /path/to/gold_v2 \
  --hybrid-manifest /path/to/serving_v2/hybrid.manifest.json \
  --places-db /path/to/serving_v2/places.sqlite \
  --output /path/to/tripworld-hybrid-v2.tar.gz
```

The packager verifies model/feature hashes, exercises inference, and checks that
place search matches the Gold snapshot. It preserves learned weights and the
optional `rerank.json`, relocates only retrieval-manifest asset references, and
includes upstream provenance. The archive contains a versioned `model-bundle.json`
with a complete file inventory. The `.sha256` and `.manifest.json` sidecars describe
the exact release. Upload these to a versioned release and configure the archive
URL and SHA-256 in Render. No training tables or raw user trips are needed.
An approved production artifact is still required; local diagnostic artifacts do
not establish prediction-time model quality.

Set `TRIPWORLD_RANKER_RUN_DIR` to the directory containing the trusted
`manifest.json` and `ranker.joblib`. Set `TRIPWORLD_GOLD_DIR` to that run's
matching `pois_clean.parquet` and `feat_poi_stats_foldN.parquet` directory.
Install `requirements.txt` on Python 3.12. The published past-place database
or a matching custom one is also required.

Those two directory overrides are unnecessary when using the automatic bundle
installer; the backend discovers the installed `current/run` and `current/gold`.

FastAPI loads the validated adapter once per worker. With absent, incompatible,
or unsupported assets, recommendation and feedback requests return 503.
`/health` checks HTTP liveness. The configured popularity and LightGBM diagnostic
passed local serving tests. The production artifact and deployment checks are
recorded in the integration report. [Backend integration report](../ml/ranking/integration/11_BACKEND_INTEGRATION_REPORT.md)

`GET /ready` exercises real trained-model inference and returns its version,
retrieval version, and destination coverage. Missing assets or inference errors
return 503. The Render Blueprint uses `/ready` so a search-only process cannot
be mistaken for a working recommender deployment. Next.js exposes `/api/ready`.
Provision and verify the bundle before deploying. The Render build runs
`python -m backend.install_model_bundle --required` before the catalog download,
so missing model settings produce a specific build error instead of a startup
that repeatedly fails `/ready`.

The Blueprint declares both bundle variables with `sync: false`. For an existing
Render service, set them in its **Environment** page: adding `sync: false` to a
Blueprint does not populate settings on an already-created service. Re-deploy,
then require `/ready` to return HTTP 200 and the expected real model version.
Installing `places.sqlite` alone cannot satisfy readiness. Keep `/ready` as the
health check; switching to `/health` would conceal missing recommendation models.

The Render build installs CPU PyTorch for hybrid inference. The model installer
accepts up to 2048 MiB compressed / 2048 MiB expanded, rejects unexpected members,
links, duplicate paths, wrong checksums and incomplete/mixed-fold bundles, and
atomically selects a validated release. The catalog installer reuses the matching
model-provided database instead of downloading an incompatible older snapshot.
Use `package_model_bundle` for deployment: the older `package_hybrid_bundle` local
handoff archive has a different top-level layout.

The earlier audit measured a 1.3 GiB startup peak, exceeding Render's free 512 MiB
plan. The loader now retains compact Arrow strings and avoids a duplicate POI-ID
set; capacity must still be checked with the selected release. No paid plan is
selected automatically by this PR. Use one worker to avoid duplicating the model.

## Itinerary feedback

For dialog feedback, set `GEMINI_API_KEY` in the backend environment.
`GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`. Browsing requires no key.
See the [feedback API contract and request diagrams](../docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md).

To use a local or other OpenAI-compatible model instead (for example LM Studio
with `~/.lmstudio/bin/lms server start`), opt in with:

```sh
export AGENT_LLM_PROVIDER=openai_compatible
export AGENT_LLM_BASE_URL=http://127.0.0.1:1234/v1   # serves /chat/completions
export AGENT_LLM_MODEL=gemma-4-26b-a4b-it-mlx
export AGENT_LLM_TIMEOUT_S=8                           # optional, default 8
export AGENT_LLM_API_KEY=...                           # optional bearer token
```

The server must support `response_format` with `json_schema`. The prompt,
validation and status codes (503 unavailable, 504 timeout, 502 invalid output)
match Gemini's. For the vote-only endpoint, keep the timeout below its Next.js proxy's 10-second limit. A
local model can be several seconds slower on the first request after it idles,
so send one warm-up generation before a demo.

Explicit Generate/Update also requires server-only `ITINERARY_SIGNING_KEY` (at
least 32 bytes), shared across backend workers and stable across restarts. It
signs a 24-hour accepted-preference context, allowing viewport browsing without
Gemini. Keep this secret separate from `GEMINI_API_KEY`. Ordinary token-free
browsing needs neither key. Never use a `NEXT_PUBLIC_` name for either secret.

The Render Blueprint generates the signing secret on provisioning. For an
existing Render service, configure it before enabling generation. Locally,
export `ITINERARY_SIGNING_KEY` and `GEMINI_API_KEY` in the shell before starting
the launcher; backend environment files are not automatically loaded. To create
a signing key, use `python -c 'import secrets; print(secrets.token_urlsafe(48))'`
and save the result in your secret manager. Keep the same value across workers.

## Destination catalog

`GET /destinations/search` reads the bundled 416 KiB
`artifacts/tripworld_destinations.sqlite`: 1,165 real regions and 344 metro aliases.
Render deploys this tracked file with the backend; no data downloads, build tools,
or persistent disk are needed. Python SQLite must support FTS5. Startup checks
schema/FTS5 and clearly rejects missing or incompatible artifacts. An optional
`TRIPWORLD_DESTINATIONS_DB` override can select another file; the default path is
relative to the Python module, independent of the working directory.

The existing `q`, `limit` (20 by default, maximum 100), `offset`, `items`, and
`next_offset` contract is retained. Blank queries browse canonical regions.
Search supports token prefixes, country context, accents, and published Unicode
names, with unique region IDs before pagination. No translations, fuzzy matching,
or Japanese/Thai word segmentation are added. For `q=Kyoto`, the first item is:

```json
{"id":"Q35765","name":"Kyoto","country":"Japan","canonical_name":"Osaka","canonical_metro_label":"Osaka (Keihanshin)","matched_alias":"Kyoto"}
```

The picker displays the alias and broader metro area. Both recommendation
endpoints accept these canonical IDs and validate visited IDs against the
configured cleaned POI snapshot. With no past-place database, use **Start an
empty trip** to browse destinations.

`artifacts/tripworld_destinations.manifest.json` records source/checksum metadata;
its `_purpose` field explains that it is not runtime configuration. The server
never reads it. `artifacts/tripworld_provenance.zip` preserves all original
upstream documentation/scripts unchanged for redistribution; FastAPI never
executes them. See [artifact notices](artifacts/README.md). Notebook/export tooling
and detailed generated reports are kept separately from this runtime integration.

Run backend contract tests from the repository root:

```sh
backend/.venv/bin/pip install -r backend/requirements-test.txt
backend/.venv/bin/python -m pytest tests/test_destination_api.py tests/test_backend_contract.py
```

Source limitation: names and aliases reflect the pinned release, not all world
cities. Maui is not a destination label/alias here. An upstream oddity remains:
`Q187153` is labeled `14th arrondissement of Paris` but maps to Osaka (`Q35765`),
so Paris can match that alias. This still requires a reviewed source-data decision.


## Conversational travel buddy

`POST /agent/chat` powers **Build itinerary**. It accepts the feedback request
fields plus `message` and an optional user/assistant `history`; omit `bounds`.
It returns assistant text and grounded day/period place cards. Favorites are
required in revisions, dislikes are excluded, and selected places are signed so
browsing can reuse the plan. See the [chat contract](../docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md#conversational-planner).

It uses the same provider variables above, with a separate generous timeout:

Gemini chat uses JSON mode with the response format described in its prompt,
avoiding provider-side schema compilation failures. The backend validates the
complete response, eligible place IDs, chronological order, and favorites before
accepting or signing a plan. OpenAI-compatible chat keeps its schema output mode.

```sh
export AGENT_CHAT_TIMEOUT_S=180  # default; allowed range: >0 through 240
```

The Next.js chat proxy allows 250 seconds; hosting limits may be shorter.
The existing `/agent/feedback` API and its timeout are unchanged. A chat plan with
no votes still calls the LLM. Geographic grouping and descriptions are generated
suggestions; opening hours, availability and travel times are not live-verified.

A local smoke run on 2026-12-03 against Gemma and `lgbm_hybrid_longtail_v2`
produced a six-stop/two-day plan in 39.82 seconds and a revision in 31.11 seconds.
The revision retained the liked stop, excluded the disliked one, added two new
places, and both signed plans reproduced their results through `/recommendations`.
These are two smoke requests, not a quality benchmark.


## Frozen hybrid release

`artifacts/hybrid-longtail-v2.release.json` records the versioned download URL and
archive SHA-256 for `lgbm_hybrid_longtail_v2`. Set its `url` and `sha256` as
`TRIPWORLD_MODEL_BUNDLE_URL` and `TRIPWORLD_MODEL_BUNDLE_SHA256` in Render.
Deploy code with version-2 bundle support before selecting this archive. Remove
obsolete laptop-specific model/Gold/hybrid/catalog overrides so installed paths
are discovered. The bundle is about 1.10 GB compressed / 1.31 GB expanded; it
contains frozen model/POI assets and upstream notices, without raw training trips,
API keys or chat-LLM weights. A clean Linux x86_64 / Python 3.12 / CPU-PyTorch verification returned `/ready`
200 and reproduced all ten ranked IDs for Kyoto/Osaka, Berlin and New York. The
process peaked at **3069.9 MiB RSS** while installing/loading/probing this release;
that is a measured verification peak, not a steady-state benchmark. Record:
`artifacts/hybrid-longtail-v2.linux-verification.json`. Account for this memory
requirement before deploying; the existing free 512 MiB configuration cannot
meet that measured peak. No paid plan is selected automatically. Keep `/ready`
as the health check.
