# Deployment and reproduction

> Historical audit: the measurements and temporary paths below describe the original diagnostic run. The PR review changes feedback calibration, readiness, release installation, proxy timeouts, and memory representation. Use [the current backend setup](../../../backend/README.md#model-serving) and [PR review](../../../docs/PR25_REVIEW.md) for the updated operational contract. These reports do not provision model assets on another machine.


This procedure runs the independently verified research diagnostic. Production release remains gated on model quality, point-in-time validation, memory capacity, and live feedback verification. [Final validation](13_FINAL_VALIDATION_REPORT.md) · [Team handoff](16_TEAM_HANDOFF.md)

## Source and environment

The audit used the local `model_integration` working tree based on `e137ff7621da3f8008305b20b7b497a4dd1cc907`. Remote `main` and the merged #12–#16 references matched the backend integration report. The inference adapter, backend wiring and several tests exist as uncommitted changes. A checkout of the commit alone lacks these changes. The tested snapshot is in `/tmp/tripworld-final-audit.5XpPn2/repo`. [Integration base and file list](11_BACKEND_INTEGRATION_REPORT.md)

Use Python 3.12 and Node 24. Verification used Python 3.12.3, Ubuntu 24.04.4 under WSL2, SQLite with FTS5, Node 24.23.0, and Next.js 16.4.6. The Linux LightGBM wheel uses `libgomp.so.1`.

| Component | Verified versions |
| --- | --- |
| API | FastAPI 0.165.0, Starlette 1.10.0, Uvicorn 0.54.0, HTTPX 0.28.1 |
| Inference | DuckDB 2.0.1, NumPy 2.5.5, pandas 3.1.2, PyArrow 26.0.1, LightGBM 4.7.0, scikit-learn 1.9.1, joblib 1.6.0 |
| Verification | pytest 9.2.0, Playwright from the locked frontend dependencies, Chromium headless shell build 1255, Torch 2.15.0+cpu for the separate historical Stage 1 check |

## Select and provision the inputs

| Input | Exact selected asset |
| --- | --- |
| Source dataset | TripWorld revision `254f142dfef42104783754019f7b7f4cfbf8d9a8`. [Dataset pin and input hashes](../../../backend/artifacts/places.manifest.json) |
| Stage 1 | `stage1-popularity-score`, using the matching fold-0 statistics and cleaned POI catalog. This mode uses no neural checkpoint or embedding index. |
| Stage 2 | `lgbm_planner_popularity_diagnostic_v1` in `/tmp/tripworld-online-inference.hOR3Jg/popularity-run`. Provide `manifest.json` and `ranker.joblib` together. Joblib SHA-256 `00b5a1fdb8c685c9b61fde8ca9a8d2e22456b5fb332483de5a90f4b1dd04c553`. Manifest SHA-256 `7d1ebab468ef5c8f8ba6e2316b8413bef83c11ebb9726ca8ac9b4e2e6ce43c88`. |
| Gold inputs | `/tmp/tripworld-model-readiness.ee6EXg/current/data/gold`. Provide `pois_clean.parquet` with SHA-256 `ef428614b0e0228eae2af8d6a23115853cbefde80326b173928091f817e12d38` and `feat_poi_stats_fold0.parquet` with SHA-256 `cdedc2000b7df5f8739a1bea89fb7b88fd4b3ed282649150cee6d873adffd739`. |
| Canonical destination catalog | Tracked `backend/artifacts/tripworld_destinations.sqlite`. SHA-256 `1a0d8b6a857dcb774b6dd1fd4c37f9b82bb98d7976dedb687babf732e472324c`. |
| Past-place lookup | Release `places-2026-12-01-v1`, used at `/tmp/tripworld-audit.7ES3SW/source/data/backend/places.sqlite`. SHA-256 `b59f98a8e5ed3f14d192a9610e4d9c5197291a83c14c4de0cc87efa776fde5fa`. Startup checks its contents against the approved cleaned POIs. |

The tracked `lgbm_locality_v1_fold0.joblib` fails the active loader. The tracked `two_tower_fold0.pt` passed the separate historical retrieval probe using a matched historical Gold snapshot and scoped BGE vectors. The validated HTTP pair uses popularity and the diagnostic LambdaRank file above. An approved hybrid release would need the corresponding trained ranker and a planner-compatible treatment of month and home/prior travel. [Artifact inventory](05_MODEL_ARTIFACT_INVENTORY.md) · [Feature compatibility](07_ONLINE_FEATURE_COMPATIBILITY.md)

Offline replay additionally uses the manifest-matched candidate export, `trips_multicity.parquet`, `trip_targets_exploded.parquet`, `cv_folds.parquet`, and `feat_user_locality_taste.parquet`. The ranker manifest records those hashes. Serving only reads the two Gold inference inputs. [Exact evaluation commands](13_FINAL_VALIDATION_REPORT.md#reproduction-commands)

## Install and start

From the repository root, use an existing Python 3.12 environment or create one.

```sh
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
export TRIPWORLD_RANKER_RUN_DIR=/tmp/tripworld-online-inference.hOR3Jg/popularity-run
export TRIPWORLD_GOLD_DIR=/tmp/tripworld-model-readiness.ee6EXg/current/data/gold
export TRIPWORLD_PLACES_DB=/tmp/tripworld-audit.7ES3SW/source/data/backend/places.sqlite
```

Set the paths to the provisioned artifacts on another machine. To use the default past-place path `data/backend/places.sqlite`, unset `TRIPWORLD_PLACES_DB` and run `backend/.venv/bin/python -m backend.install_place_catalog`. To create a matching search projection from an approved cleaned snapshot, run:

```sh
backend/.venv/bin/python -m backend.place_catalog build \
  --source "$TRIPWORLD_GOLD_DIR/pois_clean.parquet" --output data/backend/places.sqlite
```

| Environment variable | Serving behavior |
| --- | --- |
| `TRIPWORLD_RANKER_RUN_DIR`, `TRIPWORLD_GOLD_DIR` | Required for real recommendations. Paths must match the loaded bundle's manifest and format. |
| `TRIPWORLD_PLACES_DB`, `TRIPWORLD_DESTINATIONS_DB` | Optional overrides for the respective existing SQLite catalogs. The default destination catalog is bundled. |
| `TRIPWORLD_HYBRID_MANIFEST` | Leave unset for the verified diagnostic. Currently, the required warm hybrid inputs are absent from the planner request contract. |
| `ITINERARY_SIGNING_KEY` | Server-only secret of at least 32 UTF-8 bytes. Needed for generation and accepted-context browsing. Keep it stable across workers. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Server-only credentials and provider model selection for explicit changed-vote requests. The default identifier in code is `gemini-3.5-flash-lite`. Live access was unverified. |
| `MODEL_API_URL` | Next.js server environment variable for the FastAPI origin. |
| `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` | The benchmark used `4`, `1`, and `4` respectively. CPU limit tests retained the same settings, which are recorded for reproducibility. |

Start FastAPI from the repository root. ASGI startup is the model-loading command and services validate the local catalog before serving.

```sh
OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=4 \
  backend/.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8142 --workers 1
```

Start the frontend in a separate terminal.

```sh
cd frontend
npm ci
NEXT_TELEMETRY_DISABLED=1 npm run build
MODEL_API_URL=http://127.0.0.1:8142 npm run start -- --hostname 127.0.0.1 --port 3042
```

## Readiness smoke test with real IDs

`/health` checks liveness. Both the direct API and the proxied result below should succeed with the selected model. Kyoto search resolves to `Q35765` and New York City search resolves to `Q60`.

```sh
curl -fsS 'http://127.0.0.1:8142/health'
curl -fsS 'http://127.0.0.1:3042/api/destinations/search?q=Kyoto'
curl -fsS 'http://127.0.0.1:3042/api/recommendations' \
  -H 'Content-Type: application/json' \
  -d '{"tripworld_region_id":"Q60","visited_place_ids":["foursquare:4d52bfb4e02754813108b8b6","foursquare:4b7ffcd1f964a520e94830e3","foursquare:4ac518cdf964a520f2a520e3"]}'
```

The observed response contained ten places. Its first result was:

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {
      "id": "foursquare:412d2800f964a520df0c1fe3",
      "name": "Central Park",
      "tripworld_region_id": "Q60",
      "locality": "New York City",
      "category": "Park",
      "lng": -73.96549701690674,
      "lat": 40.78307608904521,
      "rank": 1,
      "explanation": "Your past visits include this type of place."
    }
  ]
}
```

The optional `bounds` object takes numeric `west`, `east`, `south`, and `north`. `POST /agent/feedback` adds `session_id`, `current_place_ids`, and `feedback`. It returns the same recommendation fields plus the signed `accepted_context` and a result delta. Pass the token back with the same session and visit set for viewport browsing. An empty history list is rejected by the current public contract. An actual but unusable history can return `stage1-popularity-score`. Asset errors return 503 and invalid request IDs return 422 after model availability checks. [Real scenario captures](13_FINAL_VALIDATION_REPORT.md#real-request-scenarios) · [Feedback contract](12_FEEDBACK_INTEGRATION_REPORT.md)

## Release constraints

Use a trusted, immutable model release and a controlled path for joblib deserialization. Startup compares the model artifact with the release metadata and verifies matching catalogs. Probe a real-ID inference response separately from liveness when deploying the service. No managed environment was exercised by the audit.

The checked-in backend plan is 512 MB. The measured one-worker Linux profile requires more memory. Use the performance report to choose a staging budget and validate it under the intended traffic, provider, proxy and worker configuration. [Performance report](14_PERFORMANCE_BENCHMARK.md) · [Render compute plans](https://render.com/docs/compute-plans)
