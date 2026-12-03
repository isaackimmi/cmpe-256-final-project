# Feedback integration

> Historical audit: the measurements and temporary paths below describe the original diagnostic run. The PR review changes feedback calibration, readiness, release installation, proxy timeouts, and memory representation. Use [the current backend setup](../../../backend/README.md#model-serving) and [PR review](../../../docs/PR25_REVIEW.md) for the updated operational contract. These reports do not provision model assets on another machine.


Generate and Update itinerary use the same real candidate pool as recommendation browsing. The backend keeps the model's raw score and base explanation for each candidate, applies authenticated feedback to the full order, and then selects results for the viewport. Pending votes remain in the browser until a generation request succeeds. [Shared recommendation service](../../../backend/services/recommendations.py) · [Teammate interaction contract](../../../docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md)

## Order and score scale

LightGBM supplies finite LambdaRank scores in its native units. Relevance scores are uncalibrated. The adapter orders them descending with its stable POI-ID tie break and retains both the raw Stage 2 score and the Stage 1 score. A cold request starts with the adapter's Stage 1 order.

The integration uses a three-position weight scale in base-order units. For each eligible candidate with zero-based base position `i`, feedback priority is `-i + 3 × category_weight`. Gemini weights are finite values in `[-1, 1]` for exactly the observed canonical candidate categories. Unweighted categories use zero. The ordinal formula makes one unit of weight worth three positions of base-order priority across score scales. Candidates with equal adjusted priority follow their base order. For example, the test with raw LightGBM-like scores of 400 and 370 checks the same rank policy as the real model with small decimal scores.

The service removes accepted dislikes and reinserts eligible likes at their signed global anchor positions where possible. New likes use the prior full accepted order, with the base position available for a previously excluded POI. Existing anchors persist across viewports. Every browse starts from the base model order. The ten-result cutoff and viewport filter follow the feedback step, so deeper candidates can refill the list. Base score values and their explanation strings stay attached to the original model evidence. [Ordering implementation](../../../backend/services/recommendations.py) · [Ordering tests](../../../tests/test_recommendation_service.py)

## Accepted context and provider calls

- A token uses HMAC SHA-256 and a server-only `ITINERARY_SIGNING_KEY` of at least 32 bytes. All workers need the same key. Schema v2 binds the session ID, canonical region, sorted unique visited IDs, model version and a SHA-256 fingerprint of the retrieval version and ordered candidate IDs, categories, ranks, and raw scores. The signature also covers votes, weights, liked positions, and the 24-hour expiry. Bounds can change within the same signed session.
- Both services verify the signature and scope, then check candidate identity and all category/anchor relationships against the trusted pool. Feedback rejects duplicate current IDs and votes, foreign or visited candidates, and arbitrary client fields such as `weights`. Unsupported or malformed provider results receive an explicit error. An obsolete or mismatched token returns 409. A fresh search clears obsolete context and same-scope explicit generation can renew an expired valid token.
- The browser sends votes on Generate, Update, or manual generation Retry. The server calls Gemini for a changed, nonempty vote set. An explicit update with identical accepted votes reuses the signed weights, and empty votes restore the base order. Contextual browse validates and reuses accepted adjustments. Signed payloads are readable and can be replayed within their original valid scope. The client guards against stale responses and treats the token as opaque. [Token validation](../../../backend/services/accepted_context.py) · [Provider integration](../../../backend/services/agent.py) · [Session state](../../../frontend/hooks/useItinerarySession.ts)

## Feedback API example

This request uses the exact one-point viewport and visited POIs from the backend report. The Orix Theater vote is an eligible recommendation ID from the real ranked pool. The example response uses real model assets with a mock Gemini HTTP response of `-1` for the venue's category. The returned token is abbreviated. [Backend request and observed base result](11_BACKEND_INTEGRATION_REPORT.md#observed-http-example)

```json
{
  "session_id": "kyoto-integration-example",
  "tripworld_region_id": "Q35765",
  "visited_place_ids": [
    "foursquare:4d52bfb4e02754813108b8b6",
    "foursquare:4b7ffcd1f964a520e94830e3"
  ],
  "bounds": {"west": 135.495335, "east": 135.495335, "south": 34.678502, "north": 34.678502},
  "current_place_ids": ["foursquare:4f4cca45be77653fc3b108e3"],
  "feedback": [{"place_id": "foursquare:4f4cca45be77653fc3b108e3", "vote": "dislike"}]
}
```

Send the JSON to `POST /agent/feedback`. Its response is:

```json
{
  "model_version": "lgbm_planner_popularity_diagnostic_v1",
  "results": [],
  "accepted_context": "<server-issued token>",
  "added_place_ids": [],
  "removed_place_ids": ["foursquare:4f4cca45be77653fc3b108e3"],
  "update_summary": "0 places in this view after generation."
}
```

To browse with those preferences, send `session_id`, `tripworld_region_id`, `visited_place_ids`, and the returned `accepted_context` to `POST /recommendations`. Removing the point bounds yields replacements from the full eligible pool.

## Verification

| Layer | Observed behavior |
| --- | --- |
| Real model assets with HTTP-mocked Gemini | The FastAPI integration test sent real place names/categories to the mock provider only on the first explicit changed-vote generation. Both voted POIs were outside the tested viewport. The disliked POI stayed excluded in subsequent requests, the liked POI held its global anchor, repeated browsing was stable, and a token-free request returned its original base order. An explicit unchanged update reused the weights. |
| Mocked adapter and provider | Covered context tampering, scope mismatches, changed retrieval version or raw score, history normalization, invalid or duplicate vote IDs, missing signing configuration, provider failure, token expiration and renewal, and an exhausted pool. These checks used test-only scores and catalog literals. |
| Real browser, real catalogs and model, mock Gemini transport | Built and started Next.js and FastAPI. Playwright completed 37 checkpoints, including desktop and mobile. It exercised explicit-only generation, double-click suppression, local voting and undo, dialog/editor persistence, real history and destination change resets, stale viewport, pre-generation and old-session response rejection, feedback after an empty viewport, ten replacements from deeper candidates, and manual retry. The script deliberately delayed response delivery and returned simulated errors for failure scenarios. |

FastAPI received 12 explicit generation requests during the passing browser run. Eleven reached the mock Gemini transport. One explicit update reused the accepted weights after the simulated expiry error. The screenshots, recordings, and checkpoint log are in `/tmp/tripworld-backend-integration.xdZVwR/browser-verified`.

The real-data backend probe and mocked policy tests run with the commands in the backend report. For browser QA, start Uvicorn on 8126 and Next.js on 3026 and run the commands below. The real model, Gold and SQLite paths are the same as in the backend report. A normal provider run needs `GEMINI_API_KEY` on FastAPI. This audit verified the outbound HTTP boundary with a local stand-in and had no live Gemini credential. [Backend test commands](11_BACKEND_INTEGRATION_REPORT.md#real-assets-and-reproduction)

```sh
cd frontend
npm test
npm run build
npx tsc --noEmit
MODEL_API_URL=http://127.0.0.1:8126 npm run start -- --hostname 127.0.0.1 --port 3026
```

```sh
cd frontend
QA_BASE_URL=http://127.0.0.1:3026 \
QA_CHROMIUM="$HOME/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell" \
QA_OUTPUT_DIR=/tmp/tripworld-itinerary-qa npm run test:e2e
```

The test-only local ASGI wrapper delegated to `backend.main:app` and intercepted `httpx.AsyncClient.post` calls to the Gemini endpoint. It parsed each vote list from the prompt, summed `+1` for likes and `-1` for dislikes by category, clipped each sum to `[-1, 1]`, and returned this JSON as the Gemini response content. The app then parsed and validated it through its ordinary HTTP provider code. `tests/test_backend_model_integration.py` includes the equivalent outbound mock. Browser QA used Playwright Chromium headless shell with the Linux NSS, NSPR and ALSA libraries in `LD_LIBRARY_PATH`. [Browser QA setup](../../../frontend/README.md#checks-and-demo-capture) · [Outbound mock test](../../../tests/test_backend_model_integration.py)

To repeat the mock-backed browser run on this machine, use the backend paths from the first report and replace `backend.main:app` in the Uvicorn command with the scratch ASGI wrapper. Use a local signing key reserved for the test.

```sh
PYTHONPATH=/tmp/tripworld-backend-integration.xdZVwR \
GEMINI_API_KEY=fake-transport-key ITINERARY_SIGNING_KEY="$QA_SIGNING_KEY" \
python -m uvicorn qa_asgi:app --host 127.0.0.1 --port 8126
```

## Review and coordination

Person 4 and the backend operator should run the same browser flows with configured Gemini and the approved model bundle before publishing. Deployment also needs a shared signing key across workers and a runtime budget for the loaded artifacts. Give reviewers the intended session reset behavior at a v1-to-v2 transition or when replacing artifacts. Old contexts return 409 with a fresh-search message.

The feedback-specific runtime changes are in `backend/services/agent.py`, `backend/services/accepted_context.py`, `backend/services/recommendations.py`, and `backend/routes/agent.py`. They connect the existing frontend workflow to actual model scores, preserve the HTTP response, and authenticate accepted context. The browser tests now discover the voted POIs from the real response. The complete phase file list and reasons are in the backend report. [Changed files](11_BACKEND_INTEGRATION_REPORT.md#files-changed-in-this-integration)
