# Backend model integration

The shared recommendation service now serves validated TripWorld artifacts. The local integration passed with the real Stage 1 popularity retriever and a trained Stage 2 diagnostic LightGBM model. Production model selection and deployment remain open. [Model readiness](08_MODEL_READINESS_REPORT.md) · [Adapter validation](10_ONLINE_INFERENCE_VALIDATION.md)

## Integration base

On December 2, 2026, GitHub still reported all five PRs as merged. Live Git refs matched the initial audit. Each merge commit passed `git merge-base --is-ancestor <merge> HEAD`. Local `model_integration` and remote `main` were at `e137ff7621da3f8008305b20b7b497a4dd1cc907`. The same checkout contains the destination and past-place search, shared service, feedback endpoint, and itinerary UI. Its existing ML adapter changes were carried forward. No PR merge or branch change was needed. [Initial branch audit](02_BRANCH_AND_PR_ANALYSIS.md)

| PR | Head branch | Head commit | Merge commit |
| --- | --- | --- | --- |
| [#12, itinerary interaction contract](https://github.com/isaackimmi/cmpe-256-final-project/pull/12) | `docs/agent-backend-flow` | `7ef31ac50c3e6b6c62d251094716d46285a6e810` | `787a175612d2fe46bfe248fb2eca45b15a340347` |
| [#13, shared recommendation service](https://github.com/isaackimmi/cmpe-256-final-project/pull/13) | `refactor/recommendation-service` | `22b0106007c01af7567d6df8079f7ed44e88a0ed` | `695363b4145cc4f31b2e708536a98779e09db745` |
| [#14, feedback API](https://github.com/isaackimmi/cmpe-256-final-project/pull/14) | `feat/agent-feedback-api` | `50c0c89de9bdec64cf2b9f5d8495bedf8f6a2694` | `841fb37972bbac9b162c8f87aa7d6a106c985ef3` |
| [#15, itinerary UI](https://github.com/isaackimmi/cmpe-256-final-project/pull/15) | `feat/agent-dialog` | `c5ffc557e10971f296df96383c6ffc62c27d8962` | `0ed0ba4921ce76abb222de8f8087906238cfe643` |
| [#16, SQLite destination catalog](https://github.com/isaackimmi/cmpe-256-final-project/pull/16) | `feat/sqlite-destination-catalog` | `dacd0013d5c869963f25d36d22135fecd2d78820` | `e137ff7621da3f8008305b20b7b497a4dd1cc907` |

```sh
git ls-remote origin refs/heads/main 'refs/pull/1[2-6]/head'
for commit in 787a175 695363b 841fb37 0ed0ba4 e137ff7; do
  git merge-base --is-ancestor "$commit" HEAD && git rev-parse "$commit"
done
```

## Serving and identifier contract

FastAPI lifespan loads one validated adapter per worker. The loader checks bundle format, feature schema, fold statistics and checksum matches. Startup reads canonical IDs from the PR #16 destination SQLite file and compares the full sorted autocomplete projection with the model's cleaned POIs. The real audit comparison matched 535,862 rows across ID, name, region, locality, source category, and coordinates. This also accepts semantically identical projections exported from differently encoded Parquet files. The model startup error is logged on the server. Search and liveness remain available if the model bundle fails initialization. Both model-serving endpoints return 503 if inference is unavailable. The destination catalog retains its startup validation. [Lifecycle](../../../backend/main.py) · [Catalog compatibility check](../../../backend/place_catalog.py) · [Shared service](../../../backend/services/recommendations.py)

Both routes use the same request-specific, destination-local scored pool of up to 100 places. The adapter uses submitted visit IDs, excludes visits from candidates, and applies the verified training feature schema. The shared service applies any accepted feedback and passes the ordering and bounds to the adapter's selector. The selector caps the visible list at ten and assigns contiguous display ranks. Model explanations are derived from supported LightGBM contribution evidence or a description of destination selection. Model scores remain internal. [Online adapter](../online.py) · [Feedback integration](12_FEEDBACK_INTEGRATION_REPORT.md)

The request retains `tripworld_region_id`, the previous `destination_region_id` alias, one or more `visited_place_ids`, optional `bounds`, and optional session/context fields. Duplicate visits have set semantics. Unknown destination or past-place IDs return 422. A known region outside a configured bundle's coverage returns 503. The response retains the existing hydrated place fields, rank, explanation, and the actual `model_version`. The adapter returns `stage1-popularity-score` for its verified cold-history policy when the supplied visits contain no usable history for Stage 2. A failure loading or scoring an artifact returns an error. [HTTP schema](../../../backend/schemas/recommendations.py) · [Cold and warm behavior](09_ONLINE_INFERENCE_ARCHITECTURE.md)

Kyoto search returns `Q35765`, the canonical Osaka (Keihanshin) metro region. The seed trip uses two real London visits and sends their IDs exactly as returned by autocomplete. The result category is formatted for display, for example `schema:PerformingArtsTheater` is served as `Performing Arts Theater`. [Destination route](../../../backend/routes/search_destinations.py) · [Example trip](../../../frontend/hooks/useDemoTrip.ts)

### Observed HTTP example

```sh
curl -fsS 'http://127.0.0.1:8126/destinations/search?q=Kyoto'
curl -fsS 'http://127.0.0.1:8126/recommendations' \
  -H 'Content-Type: application/json' \
  -d '{
    "tripworld_region_id": "Q35765",
    "visited_place_ids": [
      "foursquare:4d52bfb4e02754813108b8b6",
      "foursquare:4b7ffcd1f964a520e94830e3"
    ],
    "bounds": {"west": 135.495335, "east": 135.495335, "south": 34.678502, "north": 34.678502}
  }'
```

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {
      "id": "foursquare:4f4cca45be77653fc3b108e3",
      "name": "Orix Theater",
      "tripworld_region_id": "Q35765",
      "locality": "Osaka",
      "category": "Performing Arts Theater",
      "lng": 135.495335,
      "lat": 34.678502,
      "rank": 1,
      "explanation": "Selected from places in this destination."
    }
  ]
}
```

## Real assets and reproduction

| Asset | Observed run |
| --- | --- |
| Stage 1 | `stage1-popularity-score` using the matching cleaned POIs and fold-0 statistics. This retrieval mode has no vector index or checkpoint dependency. |
| Stage 2 | `/tmp/tripworld-online-inference.hOR3Jg/popularity-run/{manifest.json,ranker.joblib}`. Diagnostic version `lgbm_planner_popularity_diagnostic_v1`, LightGBM 4.7.0 LambdaRank, format 1, 15 ordered float32 features, fold 0. Joblib SHA-256 `00b5a1fdb8c685c9b61fde8ca9a8d2e22456b5fb332483de5a90f4b1dd04c553`. |
| Model Gold input | `/tmp/tripworld-model-readiness.ee6EXg/current/data/gold/{pois_clean.parquet,feat_poi_stats_fold0.parquet}`. SHA-256 values `ef428614b0e0228eae2af8d6a23115853cbefde80326b173928091f817e12d38` and `cdedc2000b7df5f8739a1bea89fb7b88fd4b3ed282649150cee6d873adffd739`, respectively. |
| Past-place search | `/tmp/tripworld-audit.7ES3SW/source/data/backend/places.sqlite`, the versioned `places-2026-12-01-v1` export. [Release manifest](../../../backend/artifacts/places.manifest.json) |
| Destinations | Tracked `backend/artifacts/tripworld_destinations.sqlite`, 1,165 canonical region IDs. The diagnostic bundle covers all 1,165. [Destination manifest](../../../backend/artifacts/tripworld_destinations.manifest.json) |

Use Python 3.12. The popularity/LightGBM profile uses the pinned API and inference dependencies in `backend/requirements.txt`. The tested Linux LightGBM wheel links `libgomp.so.1`. The command below uses the exact local validation assets. Set equivalent paths for a different checkout and use the published SQLite installer for the default past-place path. The diagnostic bundle can be reproduced offline using the previously documented trainer command. [Offline reproduction](10_ONLINE_INFERENCE_VALIDATION.md#commands-and-test-results) · [Backend install](../../../backend/README.md#model-serving)

```sh
python -m pip install -r backend/requirements-test.txt
export TRIPWORLD_RANKER_RUN_DIR=/tmp/tripworld-online-inference.hOR3Jg/popularity-run
export TRIPWORLD_GOLD_DIR=/tmp/tripworld-model-readiness.ee6EXg/current/data/gold
export TRIPWORLD_PLACES_DB=/tmp/tripworld-audit.7ES3SW/source/data/backend/places.sqlite
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8126
```

```sh
export TRIPWORLD_TEST_RANKER="$TRIPWORLD_RANKER_RUN_DIR"
export TRIPWORLD_TEST_GOLD="$TRIPWORLD_GOLD_DIR"
export TRIPWORLD_TEST_PLACES_DB="$TRIPWORLD_PLACES_DB"
python -m pytest -q tests/test_backend_model_integration.py tests/test_agent_feedback.py \
  tests/test_accepted_context.py tests/test_recommendation_service.py tests/test_backend_contract.py \
  tests/test_destination_api.py tests/test_place_catalog.py
```

## Verification

| Test layer | Result |
| --- | --- |
| Real FastAPI inference | The adapter loaded once and handled repeat requests. Kyoto hydration matched the matching SQLite POI source. The retained pool had 100 finite Stage 2 scores, with ten displayed. A point viewport returned a candidate below the unbounded top ten. Providing an eligible destination POI as a visit excluded it and refilled the pool to 100. |
| Real personalization | On the same New York destination `Q60`, the London park history ranked Central Park first. The London museum history ranked The Metropolitan Museum of Art first. Reordering or duplicating park history IDs reproduced the original response, and the destination alias field gave the same output. |
| Asset failure and scoped errors | Missing manifests, the actual legacy joblib, unsupported planner feature requirements, and a mismatched past-place snapshot were rejected. An injected limited-coverage adapter verified 503 for a known unsupported region because the real diagnostic covers all canonical destinations. |
| Python tests | Focused HTTP, feedback, and catalog run passed 49 tests and 15 subtests. The full suite with real diagnostic and historical retrieval assets passed 135 tests and 15 subtests. The full run used the real Gold directory as the scratch checkout's `data/gold`; the historical diagnostic manifest and Torch runtime were configured as in [adapter validation](10_ONLINE_INFERENCE_VALIDATION.md). |
| Frontend | Node 24.23.0 passed all eight unit checks. Next.js 16.4.6 production build and `tsc --noEmit` passed. Playwright completed 37 checkpoints against this production build and real model FastAPI. Gemini transport was mocked. [Browser and provider results](12_FEEDBACK_INTEGRATION_REPORT.md#verification) |

One local Linux/Python 3.12 smoke run measured 7.72 seconds for startup, 0.268 seconds for its first recommendation, and 1,428,036 KiB peak process RSS. The live Uvicorn worker was observed at 1,062,264 KiB RSS after requests. These are local measurements. The checked-in Render plan allows 512 MB, so the current memory profile needs a different runtime budget or a smaller serving projection before deployment there. [Render Blueprint](../../../render.yaml) · [Render compute limits](https://render.com/docs/compute-plans)

## Files changed in this integration

| Files | Reason |
| --- | --- |
| `ml/ranking/online.py` | Exposes the adapter's required warm-request fields so the API can reject a bundle the planner cannot supply. Existing scoring and preprocessing stay in the adapter. |
| `backend/main.py`, `backend/routes/recommendations.py`, `backend/routes/agent.py` | Initialize one shared dependency at startup and delegate HTTP requests to it. |
| `backend/destination_catalog.py`, `backend/place_catalog.py` | Read canonical IDs from PR #16's catalog and verify that past-place SQLite and model Gold expose the same POI projection. |
| `backend/services/recommendations.py`, `backend/services/agent.py`, `backend/services/accepted_context.py` | Connect both paths to the same scored pool, order accepted preferences, and bind tokens to model/candidate identity. |
| `backend/schemas/recommendations.py` | Accept real version strings and pass validated bounds to the adapter's viewport implementation. |
| `backend/requirements.txt`, `backend/requirements-test.txt` | Install the model-serving dependencies and test runner through the normal backend setup. |
| `frontend/hooks/useDemoTrip.ts`, `frontend/tests/itinerary.e2e.cjs` | Use real sample IDs and drive browser checks from actual returned POIs. |
| `tests/backend_fixtures.py`, `tests/test_backend_model_integration.py`, `tests/test_accepted_context.py`, `tests/test_agent_feedback.py`, `tests/test_backend_contract.py`, `tests/test_destination_api.py`, `tests/test_place_catalog.py`, `tests/test_recommendation_service.py` | Separate scored test doubles from real-artifact HTTP checks and update contract tests for lifespan and real model versions. |
| `README.md`, `backend/README.md`, `frontend/README.md`, `ml/ranking/integration/11_BACKEND_INTEGRATION_REPORT.md`, `ml/ranking/integration/12_FEEDBACK_INTEGRATION_REPORT.md` | Record current startup, API, test, and review instructions. |

## Release blockers and coordination

| Owner | Evidence and next step before release |
| --- | --- |
| Person 1, data | Package the approved cleaned POI snapshot and fold/time-safe statistics with provenance. The diagnostic files are local and the production application needs the matching autocomplete projection. |
| Person 2, retrieval | Supply the versioned planner-compatible Stage 1 release, including a checkpoint if applicable, ordered POI IDs, matched embeddings or index, fold statistics, and coverage. The historical neural checkpoint has only the verified replay and scoped diagnostics. |
| Person 3, ranking | Supply a matched production LightGBM run manifest, artifact, exact feature order, and representative point-in-time evaluation. The tracked older joblib fails startup validation. The current diagnostic Stage 2 scored 0.26476 NDCG@10 versus Stage 1's 0.26980 on the prior fold-0 comparison. Use this bundle for integration checks and evaluate a qualified pair before selecting a production release. [Model evaluation](06_MODEL_EVALUATION_REPORT.md) · [Diagnostic evaluation](10_ONLINE_INFERENCE_VALIDATION.md) |
| Person 4 and backend operator | Coordinate planner input requirements with the model owners. The current UI supplies visit IDs, so startup rejects warm bundles requiring month or home/prior-travel inputs. Agree on capacity, artifact provisioning, and a real Gemini test before publishing. [Feature compatibility](07_ONLINE_FEATURE_COMPATIBILITY.md) · [Feedback integration](12_FEEDBACK_INTEGRATION_REPORT.md) |
