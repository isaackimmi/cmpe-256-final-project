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

Place the shared database at `data/backend/places.sqlite`, or build it from
`data/gold/pois_clean.parquet` using your ML environment from the repository root:

```sh
python -m pip install duckdb
python -m backend.place_catalog build
```

Rebuild after changing the cleaned POIs. For a database stored elsewhere, set
`TRIPWORLD_PLACES_DB` to its path before starting the backend.
