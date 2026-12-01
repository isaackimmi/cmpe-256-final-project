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
No ML packages, manual upload, download URL setting, or persistent disk are needed.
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
names. It serves autocomplete only; this does not enable real model inference
or change the recommendation service's history validation. See
[release/build details](artifacts/PLACES.md).

For dialog feedback, set `GEMINI_API_KEY` in the backend environment.
`GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`. Browsing requires no key.
See the [feedback API contract and request diagrams](../docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md).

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

The picker displays the alias and broader metro area. Past-place search uses the
separately built cleaned-POI catalog described above; recommendations remain sample-backed. Kyoto/Osaka (`Q35765`) and London (`Q84`)
have `stub-v1` sample results; other valid destination IDs return 503 until model
integration is ready. Unknown IDs return 422. Catalog coverage is not model coverage.
The shared service still validates visit history against sample POIs; connecting
cleaned-POI history to ranking belongs to the model-serving adapter. With no
past-place database, use **Start an empty trip** to browse destinations; past-place
search remains unavailable until its separate database is provisioned.

`artifacts/tripworld_destinations.manifest.json` records source/checksum metadata;
its `_purpose` field explains that it is not runtime configuration. The server
never reads it. `artifacts/tripworld_provenance.zip` preserves all original
upstream documentation/scripts unchanged for redistribution; FastAPI never
executes them. See [artifact notices](artifacts/README.md). Notebook/export tooling
and detailed generated reports are kept separately from this runtime integration.

Tests need only backend test dependencies, from the repository root:

```sh
backend/.venv/bin/pip install -r backend/requirements-test.txt
backend/.venv/bin/python -m unittest discover -s tests -p 'test_destination*.py' -v
backend/.venv/bin/python -m unittest discover -s tests -p test_backend_contract.py -v
```

Source limitation: names and aliases reflect the pinned release, not all world
cities. Maui is not a destination label/alias here. An upstream oddity remains:
`Q187153` is labeled `14th arrondissement of Paris` but maps to Osaka (`Q35765`),
so Paris can match that alias. This still requires a reviewed source-data decision.
