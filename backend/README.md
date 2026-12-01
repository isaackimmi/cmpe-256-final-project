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
