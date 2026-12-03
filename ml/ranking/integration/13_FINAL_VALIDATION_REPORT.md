# Final validation of the TripWorld recommender

**Readiness decision.** The integrated application is fit for a local diagnostic demonstration with the audited popularity and LightGBM artifacts. Production release is blocked. The diagnostic lowers NDCG@10 against its own Stage 1 baseline, the retrospective evaluation uses history unavailable at prediction time, the public request rejects a genuinely empty history, and live Gemini and the deployment environment remain unverified. The checked-in 512 MB service plan is below the measured process footprint. [Performance](14_PERFORMANCE_BENCHMARK.md) · [Handoff](16_TEAM_HANDOFF.md)

The audit used the uncommitted `model_integration` working tree based on `e137ff7621da3f8008305b20b7b497a4dd1cc907`. Remote `main` and PR #12–#16 head refs matched the earlier integration. The isolated tree, scripts and evidence are under `/tmp/tripworld-final-audit.5XpPn2`. The audit left the implementation work in place. [Integration base](11_BACKEND_INTEGRATION_REPORT.md#integration-base)

## Offline evaluation with real data

On 89,201 Gold fold-0 trips, I validated the manifest for `lgbm_planner_popularity_diagnostic_v1`, loaded its LightGBM 4.7.0 checkpoint, and replayed the repository's feature query and batch prediction writer. The 8,880,988 Stage 1 and Stage 2 prediction rows reproduced byte-for-byte. The two reproduced output SHA-256 values are `d0b6a43eeee400173299cb9292580f87a891049c78000657277cfe8859b91ca7` and `b104f08b71d79735075ab085dbe053aa566c43161ccece326846faa12112f2f1`. The same prediction keys were scored across methods. Relevance was each trip's distinct eligible Gold targets, POI ID broke score ties, and Precision@10 uses a fixed denominator of ten. The external review-count comparator ranks the same pool and measures ordering only. [Official replay](/tmp/tripworld-final-audit.5XpPn2/evidence/official-benchmark.json) · [Checkpoint replay](/tmp/tripworld-final-audit.5XpPn2/evidence/rescore.log) · [Extended metrics](/tmp/tripworld-final-audit.5XpPn2/evidence/extended-metrics.jsonl)

| Method on the same candidate pool | Recall@100 | NDCG@10 | Recall@10 | Precision@10 | Hit rate@10 | MRR@10 | Catalog coverage@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Google review count within Stage 1 pool | 0.69000 | 0.15052 | 0.20476 | 0.05171 | 0.39942 | 0.19665 | 0.02228 |
| Stage 1 destination popularity | 0.69000 | 0.26980 | 0.35062 | 0.08853 | 0.58875 | 0.33193 | 0.02228 |
| Stage 2 diagnostic LambdaRank | 0.69000 | 0.26476 | 0.35064 | 0.08829 | 0.59109 | 0.32346 | 0.03361 |

All trips had ten or more candidates, and 86,471 reached 100. The mean was 99.56, the range 51–100, and 77,692 trips had at least one relevant candidate in the pool. Ranking cannot improve the fixed pool's Recall@100. The paired Stage 2 minus Stage 1 NDCG@10 delta was `-0.005035`, with a 95% user-cluster bootstrap interval `[-0.005867, -0.004199]`. Recall@10 changed by `+0.0000284`, interval `[-0.001109, 0.001185]`. The 2,000 resamples used 27,194 users and seed 42. Hit rate and catalog coverage increased. The primary order-sensitive metric fell, precision and MRR fell, and the Recall@10 gain is indistinguishable from zero in this retrospective test. [Paired analysis](/tmp/tripworld-final-audit.5XpPn2/evidence/quality.log)

The separate **383-trip historical retrieval evaluation** was recomputed from the saved score exports. Popularity, semantic BGE, frozen Two-Tower, and hybrid RRF reproduced Recall@100 of `0.45000`, `0.07410`, `0.49083`, and `0.48978`, respectively. NDCG@10 reproduced `0.17699`, `0.00505`, `0.19549`, and `0.19669`. The real-asset regression also loaded the historical Two-Tower checkpoint and its aligned BGE vectors and retrieved actual POIs. These are scoped historical Stage 1 checks. They do not establish quality for a matched hybrid Stage 2 release. [Regional metrics](/tmp/tripworld-final-audit.5XpPn2/evidence/regional-metrics.jsonl) · [Regional setup](06_MODEL_EVALUATION_REPORT.md#four-destination-stage-1-replay)

### Feature parity and leakage findings

For 128 deterministic held-out trips, I supplied the actual archived POI lists to the online adapter and compared them with the offline matrix for those memberships. Across 12,733 common candidate rows, all 15 ordered `float32` features matched numerically, including defaults. Candidate IDs, scores, and full orders matched on every sampled trip. The comparable replay uses whole archived histories. The visitor cases below independently supplied hand-selected real POIs. The API fetches no historical taste rows during live inference. [Feature parity evidence](/tmp/tripworld-final-audit.5XpPn2/evidence/online-parity.json) · [Online feature setup](07_ONLINE_FEATURE_COMPATIBILITY.md)

| Audit check | Verified result |
| --- | --- |
| Outer fold and join isolation | Zero shared fitting and fold-0 users, crossed or mismatched user folds, within-trip history/target POI overlap, invalid target regions, or duplicate taste keys. All 687,173 POI statistic rows matched the rebuilt fold-filtered tourist and training-user count checks. The model fit used fixed trees and did not early-stop on fold 0. |
| History timestamps | **Prediction-time leakage persists.** On a decision immediately before destination start, 82,936 of 89,201 fold-0 trips lost at least one history POI, removing 1,521,072 distinct trip–POI pairs. 22,742 fell below three visits. The raw inputs contain at-or-after-start home or earlier-trip visits. |
| Stage 1 inputs to the ranker fit | **Own-target information reaches fitting features.** Reconstructed the exact 4,446 informative groups and 442,359 fitted rows. All 10,419 positive rows received one count from the fitting user's own target in the exported `stage1_score`. The direct `log_train_tourist_visits` correction does not alter Stage 1 score or its derived rank/membership. The outer fold excludes its own users from those counts. Cross-fit priors and retrieval for fitting rows before a production evaluation. |
| Planner-shaped availability | 190,377 of 3,092,970 fold-0 history rows are absent from the recommendable autocomplete projection under its eligibility rules, across 53,944 trips. Sparse and UI-selectable history needs its own evaluation. Off-fold priors also span the corpus timeline, and a prediction-time review snapshot was unavailable. |

These findings prevent a leakage-free, pre-trip quality claim. Rebuild time-censored histories and point-in-time item priors, cross-fit Stage 1 features for the ranker, and repeat a user-disjoint holdout under the selectable-history contract. [Fold and prior audit](/tmp/tripworld-final-audit.5XpPn2/evidence/folds-audit.log) · [Timestamp replay](/tmp/tripworld-final-audit.5XpPn2/evidence/chronology.log) · [Fitting-prior probe](/tmp/tripworld-final-audit.5XpPn2/evidence/quality.log)

## Real request scenarios

All seven scenarios used canonical New York `Q60`. The nature, culture and commerce profiles contain real POIs from the matching cleaned snapshot, hand-selected for this audit. Requests traveled through the built Next.js proxies to Uvicorn. A separate response from uninstrumented FastAPI matched the nature case exactly. The seven requested scenarios produced 13 recorded HTTP responses, including control and follow-up calls. The appendix preserves those request and response bodies with token values redacted. A scratch-only observer captured every candidate ID, retrieval score and rank, ordered features, raw Stage 2 score and adjustment order. [Full model traces](/tmp/tripworld-final-audit.5XpPn2/evidence/scenario-events.jsonl) · [Original HTTP captures](/tmp/tripworld-final-audit.5XpPn2/evidence/scenario-http.json) · [Uninstrumented result](/tmp/tripworld-final-audit.5XpPn2/evidence/plain-smoke.json)

| Scenario and expectation | Observed HTTP and candidates | Final order or outcome |
| --- | --- | --- |
| 1. Nature visits, elevate parks | 200, 100 candidates, `lgbm_planner_popularity_diagnostic_v1` | Central Park 0.74668, Met Museum 0.39177, Times Square 0.07033. Washington Square Park reached rank 5 from Stage 1 rank 32. |
| 2. Museums and historical landmarks, elevate culture | 200, same 100 candidates and version | Met Museum 1.09538, Times Square 0.05545, Central Park −0.12688. MoMA reached rank 7. Two distinct Empire State Building records appeared. |
| 3. Restaurants and shopping, promote matching categories | 200, same 100 candidates and version | Met Museum 0.45068, Times Square 0.11880, Central Park −0.25641. Hard Rock Cafe reached rank 9 from Stage 1 rank 33. Macy's received a relevant category signal yet stayed below ten. General popularity still dominated the top of this profile. |
| 4. No travel history, obtain cold recommendations | **422**, zero candidates and no model response | Public request validation rejected `visited_place_ids: []`. Direct adapter replay returned 100 actual popularity candidates and no Stage 2 scores. The separate local-only control returned 200 and 100 popularity candidates, excluding the submitted Central Park ID. |
| 5. Change the viewport, keep the same ranked pool | 200, 100 candidates, same Stage 2 scores as scenario 1 | The Midtown rectangle returned Times Square, Apple Fifth Avenue and Empire State Building first. All ten coordinates were within bounds. |
| 6. Apply a like and a dislike only on explicit generation | 200, 100 base candidates, same Stage 2 version | Accepted Central Park dislike and Met like. Times Square, Met Museum, Apple Fifth Avenue led the returned order. Accepted browsing reused weights and excluded Central Park through pan and reset. |
| 7. Feedback failure and manual retry | 503, then 200 after explicitly resending the same body. Base scoring produced 100 candidates on both attempts. | The forced provider error returned `Gemini is unavailable. Please retry.` The previous token still returned the prior ten. The retry accepted the same pending votes and produced the order from scenario 6. |

There was no scoring pool for the invalid request in scenario 4. The direct adapter and same-destination-visit control both declared `stage1-popularity-score` and omitted LightGBM features and scores. In the direct result, Times Square, Central Park and the Met led. In the local-visit control, Times Square, the Met and MoMA led. [Direct empty-adapter trace](/tmp/tripworld-final-audit.5XpPn2/evidence/empty-adapter.json)

### What the histories changed

The three warm profiles used identical Stage 1 scores, IDs and ranks. The differences below came from applying the same LightGBM checkpoint to each profile's feature matrix. Candidate comparisons use canonical IDs.

| Candidate and profile | History regions / usable POIs | Category visits / share | Mean area supply share | Opportunity lift | Raw score |
| --- | ---: | ---: | ---: | ---: | ---: |
| Central Park, nature | 1 / 3 | 3 / 1.00000 | 0.008286 | 75.26985 | 0.74668 |
| Central Park, culture | 2 / 3 | 0 / 0 | 0 | 0 | −0.12688 |
| Met Museum, nature | 1 / 3 | 0 / 0 | 0 | 0 | 0.39177 |
| Met Museum, culture | 2 / 3 | 2 / 0.66667 | 0.012543 | 38.00195 | 1.09538 |
| Hard Rock Cafe, commerce | 2 / 4 | 2 / 0.50000 | 0.221240 | 2.21004 | −1.66467 |
| Macy's, commerce | 2 / 4 | 1 / 0.25000 | 0.003824 | 28.33153 | −2.96973 |

The observed fitted signal reflects exact `venue_schema` values. Apple Fifth Avenue is an Electronics Store. It kept the category-count default of zero with Department Store and Store history and still ranked in the top five. These three examples illustrate how the model responds to category matches in individual requests.

### Feedback priorities

Verified with the real model and mock Gemini HTTP. The returned weights were Park `-1` and Museum `+1`. The app excluded the disliked ID and sorted other candidates by zero-based base position with priority `-position + 3 × weight`. The liked Met had a position-1 anchor, so the final rank remained 2. This priority is kept separate from the base model score.

| New rank | Place | Base rank | Raw score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: |
| 1 | Times Square | 3 | 0.07033 | −2 |
| 2 | Met Museum | 2 | 0.39177 | 2, with anchor |
| 3 | Apple Fifth Avenue | 4 | −1.19817 | −3 |
| 4 | Empire State Building | 6 | −1.26870 | −5 |
| 5 | MoMA | 9 | −1.54712 | −5 |
| 7 | Washington Square Park | 5 | −1.23885 | −7 |
| Excluded | Central Park | 1 | 0.74668 | Excluded |

The provider stub observed one successful explicit call in scenario 6 and one failed plus one successful retry call in scenario 7. It received zero calls for viewport browsing or use of the previous accepted context. [Provider and scores evidence](/tmp/tripworld-final-audit.5XpPn2/evidence/scenario-events.jsonl)

## Automated regression and teammate acceptance

| Layer | Result |
| --- | --- |
| Pytest default `tests` selection | 135 passed, 15 passing subtests, 0 failed, 0 skipped. |
| Pytest explicit `tests ml/ranking` selection | 146 passed, 15 passing subtests, 0 failed, 0 skipped, in 175.28 s. This includes the default selection. |
| Frontend Node tests | 8 passed, 0 failed, 0 skipped. |
| Frontend build and `tsc --noEmit` | Both passed. |
| Playwright default desktop and mobile flows | 37 checkpoints passed, 0 failed. All modes ran. Real catalogs, real model and mock outbound Gemini HTTP. |

The opt-in model tests ran with the real diagnostic paths, and the historical retrieval check used actual historical assets. Synthetic fixtures covered ineligible IDs, model failures, unsupported canonical regions, signed context failures, and all-disliked pool behavior. The diagnostic covers all 1,165 canonical regions, so the unsupported-known-region propagation required a scoped mock. [Python logs](/tmp/tripworld-final-audit.5XpPn2/evidence/all-python-tests.log) · [Browser results](/tmp/tripworld-final-audit.5XpPn2/evidence/browser/browser-results.json)

| Teammate acceptance behavior | Verification |
| --- | --- |
| Open dialog, vote, undo, edit unchanged input, pan or zoom | Playwright observed no feedback generation from these actions. |
| Explicit Generate/Update and manual retry | Playwright exercised pending votes, progress and duplicate-click suppression. It sent 12 explicit generation requests to FastAPI, with 11 mock provider calls. An unchanged accepted update reused weights. |
| Preserve pending and accepted state | Dialog close and reopen, unchanged editor, older accepted snapshot on failure, and empty viewport while voting passed. Browser retries preserved the draft. |
| Reset on actual destination/history change or fresh Find places | Changed selections and intentional identical-input fresh searches cleared state. An equivalent Kyoto selection preserved it. |
| Out-of-viewport votes and accepted dislikes | Full-pool verification accepted hidden votes, retained liked anchors, filtered disliked IDs across pan and full-destination reset, and refilled ten visible dislikes from deeper candidates. |
| Stale and failed requests | Browser timing injection tested old-session, older viewport and pre-generation messages. The latest successful view and draft survived simulated generation and viewport errors. Manual retry recovered both. The direct provider mock also exercised FastAPI's real 503 conversion. |
| Integrity and missing assets | Tests exercised stale/expired/tampered contexts, changed scores or retrieval versions, incompatible model files, unavailable assets and signing configuration. Real API failures exposed status and detail without serving sample recommendations. |

Live Gemini, provider quota/latency and production load-balancer behavior were unverified. Empty-history requests returned 422 with the intact regression suite. The first fitting-prior audit query stopped on an ambiguous `user_id` reference. I qualified the join and reran the same cohort.

## Final diff review

| Finding | Review disposition |
| --- | --- |
| Changes outside ranking | Startup, schemas, the shared service, SQLite consistency checks and the frontend example trip are integration dependencies. The larger browser rewrite adjusts fixture-bound assertions to real outputs and belongs in Person 4's review. The existing route, UI session and provider architecture were reused. |
| Unnecessary or obsolete paths | `backend/catalog.py` still contains demo fixtures and is imported by test support. The serving routes have no fixture dependency. The map still has a `demo-maui` camera branch outside canonical destination flow. The older direct ranker facade can use a legacy fallback and is separate from FastAPI's validated adapter. These are cleanup candidates outside this audit. |
| Overlap risk | The changes touch PR #13's recommendation service, PR #14's accepted context and feedback, PR #15's browser QA, and PR #16's catalogs and example IDs. Those heads are merged into the current base. Coordinate any concurrent provider, search, session, schema or catalog changes with their owners before publishing. |
| Public-request limits | `visited_place_ids` has a minimum and no upper bound in the backend schema. The checked-in routes also show no per-user rate or cost gate for anonymous Gemini calls. Review maximum body/history sizes, rate limits and provider budgets at the service edge before public use. |
| Model and preference trust | HMAC scope, expiry, model/pool binding and normalized history validation passed. Tokens are readable, scope-replayable preference data. Minimize logging and retain signing configuration across workers. The joblib format requires trusted artifact delivery. The colocated SHA-256 manifest checks integrity, and publisher trust requires a release process. |
| Product and data gaps | No-history users cannot reach inference through the current frontend/API. Two distinct Empire State Building POIs about 40 m apart appeared in one top ten under different categories. A unique canonical ID check alone does not solve place-level duplicate recommendations. Resolve the intended user experience and upstream identity policy before release. |
| Readiness and capacity | HTTP liveness can succeed with failed model initialization. An actual recommendation should gate readiness. Memory, explanation latency, provider retry budgets and concurrency need validation on the target deployment. |

`git diff --check` passed and the index was empty. The underlying uncommitted integration is the artifact tested here. [Full change inventory](11_BACKEND_INTEGRATION_REPORT.md#files-changed-in-this-integration)

## Reproduction commands

Run these in the audited isolated working tree. `audit_env.sh` records exact paths and thread settings used here. The browser server commands use two terminals. The scratch logs preserve the commands' outputs and failures of any audit-only probes.

```sh
cd /tmp/tripworld-final-audit.5XpPn2/repo
source /tmp/tripworld-final-audit.5XpPn2/audit_env.sh
export GOLD="$TRIPWORLD_GOLD_DIR"
"$ML_PY" -m ml.ranking.benchmark --gold-dir "$GOLD" --run-dir "$MODEL_RUN"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$QA_ROOT/replay_fold.py" "$QA_ROOT/evidence" "$GOLD" "$MODEL_RUN"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$QA_ROOT/quality_checks.py" "$GOLD" "$QA_ROOT/evidence"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$READINESS/diagnostics/eval_metrics.py" "$GOLD" \
  "$QA_ROOT/evidence/stage1-replayed.parquet" "$QA_ROOT/evidence/stage2-replayed.parquet" \
  "$QA_ROOT/evidence/review-count-same-pool.parquet"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$READINESS/diagnostics/data_checks.py"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$READINESS/diagnostics/chronology.py"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$QA_ROOT/online_parity.py" "$GOLD" "$MODEL_RUN" "$QA_ROOT/evidence"
PYTHONPATH="$PWD:$QA_ROOT" "$ML_PY" "$READINESS/diagnostics/eval_metrics.py" "$READINESS/regional/gold" \
  "$READINESS/regional/preds/popularity_scope_fold0.parquet" "$READINESS/regional/preds/semantic_faiss_fold0.parquet" \
  "$READINESS/regional/preds/two_tower_scope_fold0.parquet" "$READINESS/regional/preds/hybrid_stage1_fold0.parquet"
```

```sh
export TRIPWORLD_TEST_GOLD="$GOLD" TRIPWORLD_TEST_RANKER="$MODEL_RUN" TRIPWORLD_TEST_PLACES_DB="$PLACES_DB"
export TRIPWORLD_TEST_HISTORICAL_GOLD="$READINESS/historical/data/gold"
export TRIPWORLD_TEST_HYBRID_MANIFEST=/tmp/tripworld-online-inference.hOR3Jg/hybrid-diagnostic.json
PYTHONPATH="$READINESS/neural-env/lib/python3.12/site-packages" \
  "$ML_PY" -m pytest -q -r a -p no:cacheprovider tests ml/ranking
cd frontend
npm test
NEXT_TELEMETRY_DISABLED=1 npm run build
npx tsc --noEmit
```

```sh
# Backend terminal, from the scratch repository root with audit_env.sh loaded.
QA_TRACE=1 QA_MOCK_PROVIDER=1 QA_EVENTS="$QA_ROOT/evidence/scenario-events.jsonl" \
GEMINI_API_KEY=local-audit-mock ITINERARY_SIGNING_KEY=local-audit-test-fixture-key-32-bytes \
  "$ML_PY" -m uvicorn audit_asgi:app --host 127.0.0.1 --port 8142

# Frontend terminal, from the scratch frontend directory.
MODEL_API_URL=http://127.0.0.1:8142 NEXT_TELEMETRY_DISABLED=1 \
  npm run start -- --hostname 127.0.0.1 --port 3042

# Scenario driver, from the scratch repository root.
"$ML_PY" "$QA_ROOT/run_scenarios.py" "$QA_ROOT/evidence/scenario-http.json"

# Browser regression, from the scratch frontend directory.
QA_BASE_URL=http://127.0.0.1:3042 QA_OUTPUT_DIR="$QA_ROOT/evidence/browser" \
QA_CHROMIUM="$HOME/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell" \
LD_LIBRARY_PATH=/tmp/cheesecake-audit.i8lFdjqH/browser-deps/usr/lib/x86_64-linux-gnu npm run test:e2e
```

See the deployment guide for an uninstrumented startup. The test backend used local-only placeholder credentials for the outbound mock. [Standard startup and smoke test](15_DEPLOYMENT_GUIDE.md#install-and-start) · [Benchmark commands](14_PERFORMANCE_BENCHMARK.md#exact-replay)

## Recorded API bodies and selected score traces

The captures below include the complete request and response bodies. Accepted token values were redacted and replaced with short SHA-256 prefixes to identify reuse. The score columns are the internal values for returned IDs, separate from the API body. Full candidate matrices and unfloored values are available in the model trace.

<details>
<summary>1. Nature history</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-parks",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ]
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:412d2800f964a520df0c1fe3", "name": "Central Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.96549701690674, "lat": 40.78307608904521, "rank": 1, "explanation": "Your past visits include this type of place."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 4, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 6, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 9, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 10, "explanation": "Past travelers visited this place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:412d2800f964a520df0c1fe3` | 2 | 60.03980 | 0.74668 | — |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | — |
| 3 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | — |
| 4 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | — |
| 5 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | — |
| 6 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | — |
| 7 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | — |
| 8 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | — |
| 9 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | — |
| 10 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | — |

</details>

<details>
<summary>2. Museum and historical history</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-culture",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4ae2d9f8f964a5208d8f21e3",
    "foursquare:4ac518d2f964a5203da720e3",
    "foursquare:4c555a6930f92d7f418ff8bb"
  ]
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 1, "explanation": "Your past visits include this type of place."},
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:412d2800f964a520df0c1fe3", "name": "Central Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.96549701690674, "lat": 40.78307608904521, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 4, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 6, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 7, "explanation": "Your past visits include this type of place."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 10, "explanation": "Past travelers visited this place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 1.09538 | — |
| 2 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.05545 | — |
| 3 | `foursquare:412d2800f964a520df0c1fe3` | 2 | 60.03980 | -0.12688 | — |
| 4 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.20117 | — |
| 5 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.22768 | — |
| 6 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.25327 | — |
| 7 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.35199 | — |
| 8 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.54926 | — |
| 9 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.64093 | — |
| 10 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.69781 | — |

</details>

<details>
<summary>3. Restaurant and shopping history</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-commerce",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4ac518caf964a520aca520e3",
    "foursquare:56f52a30498ecc8082f90ad0",
    "foursquare:4abf8c03f964a520079120e3",
    "foursquare:4ac518eff964a52064ad20e3"
  ]
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:412d2800f964a520df0c1fe3", "name": "Central Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.96549701690674, "lat": 40.78307608904521, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 7, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:428a8580f964a52083231fe3", "name": "Hard Rock Cafe", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Restaurant", "lng": -73.98661120492818, "lat": 40.75703518267677, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 10, "explanation": "Past travelers visited this place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.45068 | — |
| 2 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.11880 | — |
| 3 | `foursquare:412d2800f964a520df0c1fe3` | 2 | 60.03980 | -0.25641 | — |
| 4 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.28934 | — |
| 5 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.29416 | — |
| 6 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.32067 | — |
| 7 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.55670 | — |
| 8 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.64225 | — |
| 9 | `foursquare:428a8580f964a52083231fe3` | 33 | 7.54961 | -1.66467 | — |
| 10 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.79080 | — |

</details>

<details>
<summary>4. No history through the public API</summary>

`POST /api/recommendations` returned HTTP 422.

**Request**

```json
{
  "session_id": "audit-empty",
  "tripworld_region_id": "Q60",
  "visited_place_ids": []
}
```

**Response**

```json
{
  "detail": [
    {
      "type": "too_short",
      "loc": [
        "body",
        "visited_place_ids"
      ],
      "msg": "List should have at least 1 item after validation, not 0",
      "input": [],
      "ctx": {
        "field_type": "List",
        "min_length": 1,
        "actual_length": 0
      }
    }
  ]
}
```

</details>

<details>
<summary>4b. Same-destination visit control</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-local-only",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:412d2800f964a520df0c1fe3"
  ]
}
```

**Response**

```json
{
  "model_version": "stage1-popularity-score",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:49b79f54f964a5202c531fe3", "name": "Rockefeller Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.97876452846515, "lat": 40.75882124816907, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4a43bcb7f964a520bba61fe3", "name": "Brooklyn Bridge", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Bridge", "lng": -73.99670720100403, "lat": 40.70596749893083, "rank": 5, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 6, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4297b480f964a52062241fe3", "name": "American Museum of Natural History", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.97346136756222, "lat": 40.781120475837334, "rank": 7, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:41390580f964a520dc1a1fe3", "name": "Chelsea Market", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Store", "lng": -74.00583, "lat": 40.742427, "rank": 8, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4ae6363ef964a520aba521e3", "name": "Madison Square Garden", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Stadium Or Arena", "lng": -73.99354219436646, "lat": 40.75075196505169, "rank": 9, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:42893400f964a52054231fe3", "name": "Statue of Liberty", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Landmarks Or Historical Buildings", "lng": -74.04456853866577, "lat": 40.68933512268064, "rank": 10, "explanation": "Selected from places in this destination."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | — | — |
| 2 | `foursquare:427c0500f964a52097211fe3` | 2 | 40.61995 | — | — |
| 3 | `foursquare:4af5a46af964a520b5fa21e3` | 3 | 31.59524 | — | — |
| 4 | `foursquare:49b79f54f964a5202c531fe3` | 4 | 29.65746 | — | — |
| 5 | `foursquare:4a43bcb7f964a520bba61fe3` | 5 | 27.61935 | — | — |
| 6 | `foursquare:43695300f964a5208c291fe3` | 6 | 26.63442 | — | — |
| 7 | `foursquare:4297b480f964a52062241fe3` | 7 | 25.55067 | — | — |
| 8 | `foursquare:41390580f964a520dc1a1fe3` | 8 | 22.58862 | — | — |
| 9 | `foursquare:4ae6363ef964a520aba521e3` | 9 | 21.56914 | — | — |
| 10 | `foursquare:42893400f964a52054231fe3` | 10 | 19.62837 | — | — |

</details>

<details>
<summary>5. Midtown viewport</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-parks",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "bounds": {
    "west": -74.0,
    "east": -73.965,
    "south": 40.742,
    "north": 40.765
  }
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 2, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 4, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 5, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:428a8580f964a52083231fe3", "name": "Hard Rock Cafe", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Restaurant", "lng": -73.98661120492818, "lat": 40.75703518267677, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:49b79f54f964a5202c531fe3", "name": "Rockefeller Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.97876452846515, "lat": 40.75882124816907, "rank": 8, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:43a48f1bf964a520502c1fe3", "name": "Top of The Rock", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.979687, "lat": 40.759157, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:3fd66200f964a520d7f11ee3", "name": "W 42nd St & Bryant Pk", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9836287498474, "lat": 40.75387292806952, "rank": 10, "explanation": "Your past visits include this type of place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | — |
| 2 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | — |
| 3 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | — |
| 4 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | — |
| 5 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | — |
| 6 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.65636 | — |
| 7 | `foursquare:428a8580f964a52083231fe3` | 33 | 7.54961 | -1.75545 | — |
| 8 | `foursquare:49b79f54f964a5202c531fe3` | 5 | 29.65746 | -1.81625 | — |
| 9 | `foursquare:43a48f1bf964a520502c1fe3` | 13 | 18.61242 | -2.16670 | — |
| 10 | `foursquare:3fd66200f964a520d7f11ee3` | 22 | 10.03980 | -2.26306 | — |

</details>

<details>
<summary>6. Explicit generation with a like and a dislike</summary>

`POST /api/agent/feedback` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-parks",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "current_place_ids": [
    "foursquare:412d2800f964a520df0c1fe3",
    "foursquare:427c0500f964a52097211fe3",
    "foursquare:49b7ed6df964a52030531fe3",
    "foursquare:447bf8f1f964a520ec331fe3",
    "foursquare:40abf500f964a52035f31ee3",
    "foursquare:43695300f964a5208c291fe3",
    "foursquare:4161e400f964a520721d1fe3",
    "foursquare:430d0a00f964a5203e271fe3",
    "foursquare:4af5a46af964a520b5fa21e3",
    "foursquare:4abe7f9ef964a520068e20e3"
  ],
  "feedback": [
    {
      "place_id": "foursquare:412d2800f964a520df0c1fe3",
      "vote": "dislike"
    },
    {
      "place_id": "foursquare:427c0500f964a52097211fe3",
      "vote": "like"
    }
  ]
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 3, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 5, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 10, "explanation": "Past travelers visited this place."}
  ],
  "accepted_context": "<redacted sha256=6a1ae50542d7>",
  "added_place_ids": ["foursquare:4bcca12bb6c49c7422169491"],
  "removed_place_ids": ["foursquare:412d2800f964a520df0c1fe3"],
  "update_summary": "10 places in this view after generation."
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | -2 |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | 2 |
| 3 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | -3 |
| 4 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | -5 |
| 5 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | -5 |
| 6 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | -6 |
| 7 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | -7 |
| 8 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | -9 |
| 9 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | -10 |
| 10 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.65636 | -10 |

</details>

<details>
<summary>6b. Accepted feedback in the Midtown viewport</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-parks",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "accepted_context": "<redacted sha256=6a1ae50542d7>",
  "bounds": {
    "west": -74.0,
    "east": -73.965,
    "south": 40.742,
    "north": 40.765
  }
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 2, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:428a8580f964a52083231fe3", "name": "Hard Rock Cafe", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Restaurant", "lng": -73.98661120492818, "lat": 40.75703518267677, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:49b79f54f964a5202c531fe3", "name": "Rockefeller Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.97876452846515, "lat": 40.75882124816907, "rank": 8, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:43a48f1bf964a520502c1fe3", "name": "Top of The Rock", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.979687, "lat": 40.759157, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:3fd66200f964a520d7f11ee3", "name": "W 42nd St & Bryant Pk", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9836287498474, "lat": 40.75387292806952, "rank": 10, "explanation": "Your past visits include this type of place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | -2 |
| 2 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | -3 |
| 3 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | -5 |
| 4 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | -5 |
| 5 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | -6 |
| 6 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.65636 | -10 |
| 7 | `foursquare:428a8580f964a52083231fe3` | 33 | 7.54961 | -1.75545 | -11 |
| 8 | `foursquare:49b79f54f964a5202c531fe3` | 5 | 29.65746 | -1.81625 | -12 |
| 9 | `foursquare:43a48f1bf964a520502c1fe3` | 13 | 18.61242 | -2.16670 | -15 |
| 10 | `foursquare:3fd66200f964a520d7f11ee3` | 22 | 10.03980 | -2.26306 | -19 |

</details>

<details>
<summary>6c. Return to the full destination</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-parks",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "accepted_context": "<redacted sha256=6a1ae50542d7>"
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 3, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 5, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 10, "explanation": "Past travelers visited this place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | -2 |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | 2 |
| 3 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | -3 |
| 4 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | -5 |
| 5 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | -5 |
| 6 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | -6 |
| 7 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | -7 |
| 8 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | -9 |
| 9 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | -10 |
| 10 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.65636 | -10 |

</details>

<details>
<summary>7a. Accept the base context</summary>

`POST /api/agent/feedback` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-retry",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "current_place_ids": [
    "foursquare:412d2800f964a520df0c1fe3",
    "foursquare:427c0500f964a52097211fe3",
    "foursquare:49b7ed6df964a52030531fe3",
    "foursquare:447bf8f1f964a520ec331fe3",
    "foursquare:40abf500f964a52035f31ee3",
    "foursquare:43695300f964a5208c291fe3",
    "foursquare:4161e400f964a520721d1fe3",
    "foursquare:430d0a00f964a5203e271fe3",
    "foursquare:4af5a46af964a520b5fa21e3",
    "foursquare:4abe7f9ef964a520068e20e3"
  ],
  "feedback": []
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:412d2800f964a520df0c1fe3", "name": "Central Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.96549701690674, "lat": 40.78307608904521, "rank": 1, "explanation": "Your past visits include this type of place."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 4, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 6, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 9, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 10, "explanation": "Past travelers visited this place."}
  ],
  "accepted_context": "<redacted sha256=ade30869077e>",
  "added_place_ids": [],
  "removed_place_ids": [],
  "update_summary": "10 places in this view after generation."
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:412d2800f964a520df0c1fe3` | 2 | 60.03980 | 0.74668 | — |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | — |
| 3 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | — |
| 4 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | — |
| 5 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | — |
| 6 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | — |
| 7 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | — |
| 8 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | — |
| 9 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | — |
| 10 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | — |

</details>

<details>
<summary>7b. Failed provider call</summary>

`POST /api/agent/feedback` returned HTTP 503.

**Request**

```json
{
  "session_id": "audit-retry",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "current_place_ids": [
    "foursquare:412d2800f964a520df0c1fe3",
    "foursquare:427c0500f964a52097211fe3",
    "foursquare:49b7ed6df964a52030531fe3",
    "foursquare:447bf8f1f964a520ec331fe3",
    "foursquare:40abf500f964a52035f31ee3",
    "foursquare:43695300f964a5208c291fe3",
    "foursquare:4161e400f964a520721d1fe3",
    "foursquare:430d0a00f964a5203e271fe3",
    "foursquare:4af5a46af964a520b5fa21e3",
    "foursquare:4abe7f9ef964a520068e20e3"
  ],
  "feedback": [
    {
      "place_id": "foursquare:412d2800f964a520df0c1fe3",
      "vote": "dislike"
    },
    {
      "place_id": "foursquare:427c0500f964a52097211fe3",
      "vote": "like"
    }
  ],
  "accepted_context": "<redacted sha256=ade30869077e>"
}
```

**Response**

```json
{
  "detail": "Gemini is unavailable. Please retry."
}
```

</details>

<details>
<summary>7c. Browse on the previous token</summary>

`POST /api/recommendations` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-retry",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "accepted_context": "<redacted sha256=ade30869077e>"
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:412d2800f964a520df0c1fe3", "name": "Central Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.96549701690674, "lat": 40.78307608904521, "rank": 1, "explanation": "Your past visits include this type of place."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 3, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 4, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 5, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 6, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 9, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 10, "explanation": "Past travelers visited this place."}
  ]
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:412d2800f964a520df0c1fe3` | 2 | 60.03980 | 0.74668 | — |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | — |
| 3 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | — |
| 4 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | — |
| 5 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | — |
| 6 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | — |
| 7 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | — |
| 8 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | — |
| 9 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | — |
| 10 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | — |

</details>

<details>
<summary>7d. Explicit retry</summary>

`POST /api/agent/feedback` returned HTTP 200.

**Request**

```json
{
  "session_id": "audit-retry",
  "tripworld_region_id": "Q60",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3",
    "foursquare:4ac518cdf964a520f2a520e3"
  ],
  "current_place_ids": [
    "foursquare:412d2800f964a520df0c1fe3",
    "foursquare:427c0500f964a52097211fe3",
    "foursquare:49b7ed6df964a52030531fe3",
    "foursquare:447bf8f1f964a520ec331fe3",
    "foursquare:40abf500f964a52035f31ee3",
    "foursquare:43695300f964a5208c291fe3",
    "foursquare:4161e400f964a520721d1fe3",
    "foursquare:430d0a00f964a5203e271fe3",
    "foursquare:4af5a46af964a520b5fa21e3",
    "foursquare:4abe7f9ef964a520068e20e3"
  ],
  "feedback": [
    {
      "place_id": "foursquare:412d2800f964a520df0c1fe3",
      "vote": "dislike"
    },
    {
      "place_id": "foursquare:427c0500f964a52097211fe3",
      "vote": "like"
    }
  ],
  "accepted_context": "<redacted sha256=ade30869077e>"
}
```

**Response**

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [
    {"id": "foursquare:49b7ed6df964a52030531fe3", "name": "Times Square", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98584961891174, "lat": 40.75734624948815, "rank": 1, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:427c0500f964a52097211fe3", "name": "The Metropolitan Museum of Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.96341562271118, "lat": 40.77972902126812, "rank": 2, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:447bf8f1f964a520ec331fe3", "name": "Apple Fifth Avenue", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Electronics Store", "lng": -73.9727439, "lat": 40.7637325, "rank": 3, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:43695300f964a5208c291fe3", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -73.98585239931649, "lat": 40.74877680917326, "rank": 4, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4af5a46af964a520b5fa21e3", "name": "The Museum of Modern Art", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Museum", "lng": -73.9773416519165, "lat": 40.76158530463008, "rank": 5, "explanation": "Selected from places in this destination."},
    {"id": "foursquare:4161e400f964a520721d1fe3", "name": "Radio City Music Hall", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Music Venue", "lng": -73.97934397752239, "lat": 40.759850056828405, "rank": 6, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:40abf500f964a52035f31ee3", "name": "Washington Square Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.9974582195282, "lat": 40.73081579656163, "rank": 7, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4abe7f9ef964a520068e20e3", "name": "One World Trade Center", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Civic Structure", "lng": -74.01313304901123, "lat": 40.71306941116871, "rank": 8, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:430d0a00f964a5203e271fe3", "name": "Brooklyn Bridge Park", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Park", "lng": -73.996456, "lat": 40.702282, "rank": 9, "explanation": "Past travelers visited this place."},
    {"id": "foursquare:4bcca12bb6c49c7422169491", "name": "Empire State Building", "tripworld_region_id": "Q60", "locality": "New York City", "category": "Tourist Attraction", "lng": -73.98568124187432, "lat": 40.74844544481811, "rank": 10, "explanation": "Past travelers visited this place."}
  ],
  "accepted_context": "<redacted sha256=c55ac39b1c08>",
  "added_place_ids": ["foursquare:4bcca12bb6c49c7422169491"],
  "removed_place_ids": ["foursquare:412d2800f964a520df0c1fe3"],
  "update_summary": "10 places in this view after generation."
}
```

| Returned rank | POI ID | Stage 1 rank | Stage 1 score | Raw Stage 2 score | Adjusted priority |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `foursquare:49b7ed6df964a52030531fe3` | 1 | 94.66668 | 0.07033 | -2 |
| 2 | `foursquare:427c0500f964a52097211fe3` | 3 | 40.61995 | 0.39177 | 2 |
| 3 | `foursquare:447bf8f1f964a520ec331fe3` | 24 | 9.54426 | -1.19817 | -3 |
| 4 | `foursquare:43695300f964a5208c291fe3` | 7 | 26.63442 | -1.26870 | -5 |
| 5 | `foursquare:4af5a46af964a520b5fa21e3` | 4 | 31.59524 | -1.54712 | -5 |
| 6 | `foursquare:4161e400f964a520721d1fe3` | 23 | 9.55891 | -1.27870 | -6 |
| 7 | `foursquare:40abf500f964a52035f31ee3` | 32 | 7.56546 | -1.23885 | -7 |
| 8 | `foursquare:4abe7f9ef964a520068e20e3` | 20 | 10.56494 | -1.60028 | -9 |
| 9 | `foursquare:430d0a00f964a5203e271fe3` | 31 | 7.58133 | -1.48314 | -10 |
| 10 | `foursquare:4bcca12bb6c49c7422169491` | 30 | 7.63442 | -1.65636 | -10 |

</details>
