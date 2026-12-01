# Backend recommendations and itinerary generation

The website gets ranked places from FastAPI. The agent interprets pending likes/dislikes only after an explicit **Generate itinerary** or **Update itinerary** action. Candidate retrieval and ranking remain fixture-backed (`stub-v1`); connecting the trained model is separate work. This produces a place list, not routes, distances, dates, free-text plans, or day-by-day schedules.

## User policy

- **Build itinerary** only opens the dialog. Like, Dislike, and Undo edit pending preferences locally. They never call Gemini or change the accepted recommendations.
- The primary dialog action is **Generate itinerary**, then **Update itinerary** after the first success. **Close** is separate. No automatic Gemini mutation retries are allowed.
- Generation submits cumulative pending votes. Only success replaces the accepted context/results together. Failure preserves the last successful results and pending edits; **Retry** explicitly resubmits the failed payload.
- Pan/zoom and dialog/editor visibility preserve pending votes and accepted adjustments. Votes for temporarily invisible places remain saved; accepted dislikes remain excluded in every viewport.
- Changing the destination ID or selected visited-ID set starts a new session immediately. Opening the editor, selecting equivalent objects, and reordering the same visited IDs do not reset feedback. **Find places** explicitly starts fresh; **Back to results** resumes the unchanged session. **Search whole destination** resets bounds only.
- Old-session responses and older viewport responses cannot replace the current list. Results, sidebar ranks, and map markers share one result source.

## Shared recommendation service (#13)

`get_candidates(request)` centrally validates the destination and history and returns the **full destination pool**, excluding visited places without applying bounds or the ten-result limit. This is the single destination lookup boundary that PR #16 can later replace with SQLite IDs. Do not copy SQLite integration into this stack.

`rank_candidates(pool, votes, weights, liked_positions)` applies trusted accepted category adjustments, excludes accepted dislikes and preserves liked positions where possible. Ties keep catalog order. Rank the full pool before viewport filtering so returning to a viewport preserves accepted ranking effects. `filter_viewport` then applies bounds (including antimeridian behavior); apply the ten-result limit and contiguous display ranks last. Never invent replacement places when the pool is exhausted.

`build_recommendations` retains fixture explanations and the response's model version. Routes remain thin; the backend owns orchestration and the `ml/` package owns numerical inference/training.

### Where the real model connects later

`ml/ranking/inference.py` already exposes `load_ranker`, `predict_scores`, `top_ranked_candidates`, and `rank_candidates`. The last function currently expects a candidate Parquet path, prepared Gold tables, and optionally a canonical trip ID. It opens data and loads the artifact per invocation; it is not yet a ready-to-use online serving service.

The UI instead sends a destination region and selected past-place IDs. Connecting the two requires a serving adapter that:

- Maps real API place/destination IDs to the catalog's canonical POI and region IDs. The `demo-*` and `a1-*` fixture IDs are not model IDs.
- Builds a request-specific history and retrieves up to 100 candidates. Do not choose an unrelated dataset trip ID as a substitute for the visitor's history.
- Produces the exact ordered feature matrix expected by the artifact, using training-compatible missing-value handling and feature provenance.
- Loads the model and read-only serving data once, predicts finite scores, and returns candidates with their true model version.
- Hydrates coordinates, names, and categories from the catalog; exposes actual SHAP evidence when available.

The current model has no feedback-training loop. Session category adjustments initially modify base candidate ordering; they do not retrain LightGBM. On the real adapter, calibrate feedback weights against the model score scale rather than adding arbitrary fixture offsets to raw model scores. Keep the original model contributions separate from session adjustments in explanations.

Model packages, feature data, indexes, and system libraries must be included in the serving environment before enabling that adapter. Render currently installs only `backend/requirements.txt`; committing a joblib file alone does not make inference available. The stub/agent release must not load the heavy ML stack or require Gold exports.

## API and accepted context (#14)

`POST /recommendations` retains destination/history/bounds and accepts optional `session_id` and `accepted_context`. A token-free browse needs no signing key or Gemini key. A contextual browse verifies the token and reuses its accepted adjustments without calling Gemini.

`POST /agent/feedback` remains the explicit generation endpoint. It accepts:

```json
{
  "session_id": "browser-generated-session-id",
  "tripworld_region_id": "demo-kyoto",
  "visited_place_ids": ["a1-mamas", "a1-golf"],
  "current_place_ids": ["a1-kyocera", "demo-market", "demo-garden", "a1-weekenders"],
  "feedback": [{"place_id": "a1-kyocera", "vote": "dislike"}]
}
```

Bounds and an earlier `accepted_context` may also be supplied. Validate all current IDs and votes against the full destination/history pool, including IDs outside the viewport. Reject duplicates, foreign/visited IDs, and invalid votes before invoking Gemini. Use trusted catalog names/categories. Validate provider weights as finite values in [-1, 1], with exactly the observed categories and no duplicates. Up to 100 votes and ten current IDs are accepted. Clearing every vote explicitly generates a base context without a Gemini call because there is no feedback to interpret.

Return existing `results`, `model_version`, `added_place_ids`, `removed_place_ids`, `update_summary`, plus **accepted_context**. Generation uses the same ranked/filtering service as browsing.

### Signed token

Use a versioned HMAC-SHA256 token signed with server-only `ITINERARY_SIGNING_KEY` (at least 32 UTF-8 bytes), distinct from `GEMINI_API_KEY`. Configure the same key on all backend workers; retaining it across restarts preserves tokens. Missing configuration fails generation/contextual browsing with 503, without a provider call. Never expose it as a Next.js public variable or commit/log its value.

The token contains the session ID, destination ID, normalized visited-ID set, accepted votes, category weights, liked positions and expiry (24 hours). The signature covers the complete payload. It is **not encrypted** and is not an authentication credential; store no sensitive data in it. The frontend holds it in memory and treats it as opaque. The backend verifies signature in constant time, schema/version/expiry, matching session/trip, candidate eligibility and category/position consistency. Never accept unsigned client weights or scores. Bounds are deliberately outside the token scope so it works across viewports.

Invalid, expired, mismatched or obsolete contexts return a clear 409 instead of silently reverting to unadjusted results. The user can explicitly regenerate to obtain a fresh token. Explicit generation can renew a correctly signed expired token for the same session; ordinary browsing never accepts an expired token. Generation failure leaves the previous accepted token unchanged. Stateless signatures prevent tampering, not replay of an earlier valid token within its session; frontend session/request guards prevent stale asynchronous responses from becoming current. Tokens are not durable user storage.

## Request flows

| Action | Backend request | Gemini |
| --- | --- | --- |
| Search catalog / Find places | Search endpoints / token-free recommendations | None |
| Open dialog / vote / undo / close / open unchanged editor | None | None |
| Generate / Update / manual Retry | `/agent/feedback` with pending votes | One call when votes exist |
| Pan/zoom / Search whole destination | `/recommendations` with accepted token, if any | None |
| Change trip / fresh search | Discard old session/token, browse fresh | None |

```mermaid
sequenceDiagram
    actor User
    participant UI
    participant API as FastAPI
    participant Service as Shared recommendation service
    participant Gemini
    User->>UI: Open dialog and edit pending votes
    UI->>UI: Preserve accepted itinerary
    User->>UI: Generate / Update itinerary
    UI->>API: Session, trip, cumulative votes and current IDs
    API->>Service: Validate full eligible pool
    API->>Gemini: Votes with trusted category metadata
    Gemini-->>API: Structured adjustments
    API->>API: Validate weights and sign accepted context
    API->>Service: Rank full pool, filter viewport, limit to ten
    API-->>UI: Updated results and accepted token
    UI->>UI: Atomically accept token/results
    User->>UI: Pan or zoom
    UI->>API: New bounds and accepted token
    API->>API: Verify token and trip scope
    API->>Service: Reuse accepted ranking, then filter viewport
    API-->>UI: Updated viewport results (no Gemini call)
```

## Frontend ownership (#15)

Keep session identity, pending votes/names, accepted context and viewport request state separate. Normalize destination/history IDs to compare selections. Lift votes out of the dialog so editor/dialog unmounts do not lose them. Generation has an immediate in-flight guard and manual Retry; controls are disabled while it is pending. Closing the dialog does not cancel or clear accepted state. Capture the session identity for generation and ignore success/errors after that session is replaced.

Key recommendation queries by the entire request, including session, token and bounds. Cancel stale requests using the supplied AbortSignal; keep successful results only for the same session and accepted token, and reject old-request data. A successful generation seeds that exact query with its results so the sidebar/dialog/map switch together. Viewport failures preserve the last accepted list. Keep dialog content stable by blocking map interactions while the modal is open.

Undo remains available for accepted dislikes no longer present in the list. Out-of-viewport pending votes have visible labels so users can clear them. An empty list is a valid state; generation/undo remain reachable. The dialog uses wrapping labels and min-width containment so Undo, Close and Generate/Update fit at 390px and smaller widths. Maintain focus trapping/restoration, keyboard rating navigation, scrolling and theme support.

## Errors and validation

Request validation is 422; invalid context is 409; malformed Gemini output is 502; missing configuration/provider unavailability is 503; timeout is 504. Keep the existing eight-second total Gemini timeout below the proxy's ten-second timeout. Do not provide a fabricated provider fallback or automatic Gemini retries. In particular, a quota/authentication failure is not permission to keep retrying.

Focused checks cover local-only voting/undo/opening, explicit real generation, viewport ranking/exclusions, editor/session preservation and resets, invisible votes, stale sessions/viewports, failure/manual retry, empty recovery, token tampering/expiry/scope, and mobile containment. Run backend tests, frontend tests, TypeScript/build and targeted browser QA.

## Local stack workflow

Update #12 documentation → #13 service boundaries → #14 generation/context → #15 UI and verification on their relevant local branches. Do not push or merge during implementation. Reconcile #16's real destination IDs only after this stack is finished and merged. Trained-model serving, SQLite catalog integration, accounts, database persistence, chat and scheduling remain outside this work.
