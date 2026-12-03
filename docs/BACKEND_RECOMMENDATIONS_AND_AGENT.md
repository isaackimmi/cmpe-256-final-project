# Backend recommendations and agent integration

The website gets ranked places from FastAPI. The feedback agent sits above the same recommendation service. Votes are pending local preferences; only an explicit **Generate itinerary / Update itinerary** action submits them for interpretation. Browsing reuses the last accepted adjustments without calling Gemini. The initial implementation uses the existing sample catalog; real model serving is a separate integration.

The local hybrid planner additionally collects `dest_month` and `home_region_id`.
They are passed unchanged to inference and signed into accepted feedback context.
An actual change to month or canonical home region resets the feedback session,
just as changing destination/history does. Opening an unchanged editor preserves
feedback; a token from a different month/home is rejected even if its session ID
was reused. See [local hybrid setup](LOCAL_HYBRID.md).

This document defines the required behavior for PRs #13–#15, rather than claiming every part is already implemented. It supersedes the earlier vote-triggered Gemini calls and viewport-triggered feedback resets.

The original vote-only contract below remains supported by `/agent/feedback`. The **Build itinerary** UI now uses the [conversational planner](#conversational-planner) to accept free-text requests and produce day/period place cards. Plans are suggestions, without verified schedules or routing.

## Current code and intended boundaries

| Responsibility | Existing code | Backend integration |
| --- | --- | --- |
| HTTP request parsing and responses | `backend/routes/recommendations.py`, `backend/schemas/recommendations.py` | Keep routes thin; delegate candidate selection and formatting to `backend/services/recommendations.py`. |
| Destination lookup and sample places | `backend/destination_catalog.py`, `backend/place_catalog.py`, `backend/catalog.py` | SQLite serves real destinations and separately exported past places; recommendation candidates remain fixtures until model serving is ready. |
| Stage 1 retrieval | `ml/retrieval/` | A future serving adapter retrieves destination candidates for the supplied visit history. |
| User and locality features | `ml/features/`, `ml/ranking/features.py` | A future serving adapter assembles the request's features using the same transformations as training. |
| Stage 2 trained ranking | `ml/ranking/inference.py` | Call reusable model inference through an adapter, not a shell subprocess or notebook. |
| Saved models | `backend/artifacts/` | Load trusted model artifacts once at service startup when real serving is enabled. |
| SHAP explanations | Modeling/notebook work | Compute real per-candidate contributions in the ML serving adapter; never substitute fixture explanations for SHAP. |
| Feedback interpretation | New `backend/services/agent.py` | Call Gemini only for explicit generation/retry with votes; validate and retain accepted adjustments. |
| Feedback HTTP contract | New `backend/routes/agent.py`, `backend/schemas/agent.py` | Validate session identity/full-pool votes; return results and reusable, session-bound accepted adjustment context. |

The `ml/` package remains the home of model algorithms, feature transformations, training, and reusable numerical inference. `backend/` owns HTTP, lifecycle/configuration, adapters, and request orchestration. Do not copy model-training code into route handlers. The model itself is an artifact, not the agent or a FastAPI endpoint.

```mermaid
flowchart TB
    FE[Next.js UI] --> PROXY[Next.js API proxies]
    PROXY --> REC[POST /recommendations: search or viewport refresh]
    PROXY --> GEN[POST /agent/feedback: explicit Generate or Update]
    REC --> CONTEXT[Validate and reuse accepted context]
    CONTEXT --> SERVICE[Shared recommendation service]
    GEN --> INTERPRETER[Gemini: only when votes require interpretation]
    INTERPRETER --> ADJUST[Validated session-bound adjustments]
    ADJUST --> SERVICE
    SERVICE --> STUB[Current adapter: full sample candidate pool]
    SERVICE -. future adapter .-> RETRIEVAL[Request-specific Stage 1 retrieval and features]
    RETRIEVAL --> RANKER[Stage 2 inference in ml/ranking]
    ARTIFACTS[Trusted artifacts and prepared data] --> RANKER
    RANKER --> SCORES[Base scores and explanation evidence]
    SCORES --> SERVICE
    SERVICE --> VIEW[Apply accepted feedback, then bounds and top-ten display]
```

## Shared recommendation service

Expose the full destination/session candidate pool before viewport filtering or the display limit. Validate votes against this trusted pool, including places temporarily outside the viewport. A pool of four places cannot provide a fifth replacement. Return fewer places when alternatives run out; never invent or borrow locations from another destination.

The service retains destination/visited-ID validation, visited-place exclusions, optional viewport bounds, stable base ordering, grounded explanations, response fields, and the ten-result display limit. Its boundaries are:

1. `get_candidates(request)`: validate destination/history identity and return the full trusted session pool, independent of current bounds.
2. Apply accepted adjustments to base scores/order; exclude accepted dislikes and preserve eligible liked places in the session ordering where possible.
3. Filter the adjusted pool to viewport bounds, apply the display limit, and use `build_recommendations(...)` to attach contiguous ranks and explanations.
4. `recommend(request)`: orchestrate initial/browsing requests with validated accepted context when present. It never invokes Gemini.

Pending local votes do not alter accepted ranking until generation succeeds. Keep base scoring, accepted feedback, viewport filtering, and the final cutoff separate. The feedback service needs candidates beyond those currently displayed.

### Where the real model connects later

`ml/ranking/inference.py` already exposes `load_ranker`, `predict_scores`, `top_ranked_candidates`, and `rank_candidates`. The last function currently expects a candidate Parquet path, prepared Gold tables, and optionally a canonical trip ID. It opens data and loads the artifact per invocation; it is not yet a ready-to-use online serving service.

The UI instead sends a destination region and selected past-place IDs. Connecting the two requires a serving adapter that:

- Maps real API place/destination IDs to the catalog's canonical POI and region IDs. Destination IDs are canonical TripWorld regions; `demo-*` and `a1-*` POI fixture IDs are not model IDs.
- Builds a request-specific history and retrieves up to 100 candidates. Do not choose an unrelated dataset trip ID as a substitute for the visitor's history.
- Produces the exact ordered feature matrix expected by the artifact, using training-compatible missing-value handling and feature provenance.
- Loads the model and read-only serving data once, predicts finite scores, and returns candidates with their true model version.
- Hydrates coordinates, names, and categories from the catalog; exposes actual SHAP evidence when available.

The current model has no feedback-training loop. Session category adjustments initially modify base candidate ordering; they do not retrain LightGBM. On the real adapter, calibrate feedback weights against the model score scale rather than adding arbitrary fixture offsets to raw model scores. Keep the original model contributions separate from session adjustments in explanations.

The model integration uses a per-request score scale: each category weight in
[-1, 1] contributes at most one quarter of the candidate scores' interquartile
spread. A degenerate spread uses the score range; fully tied scores use feedback
to break ties. Cold-history requests use retrieval scores. The model's original
scores and explanations remain unchanged. Explicit dislikes are excluded and
accepted likes retain their anchors before viewport filtering and the top-ten
limit. Positive affine changes to score units preserve the adjusted ordering.

Model packages, feature data, indexes, and system libraries must be included in the serving environment before enabling that adapter. Render currently installs only `backend/requirements.txt`; committing a joblib file alone does not make inference available. The stub/agent release must not load the heavy ML stack or require Gold exports.

## User flow and request mapping

| User action | Browser / FastAPI request | Session effect | Gemini call |
| --- | --- | --- | --- |
| Search destination or previous places | Existing catalog proxies/endpoints | Typing/filtering alone does not reset feedback | None |
| Find places / explicit fresh recommendation search | `POST /api/recommendations` → `POST /recommendations` | New session; clear votes and accepted adjustments even when IDs are unchanged | None |
| Pan/zoom or Search whole destination | `POST /recommendations` via proxy with bounds and accepted context | Viewport changes only; preserve feedback | None |
| Open/close/reopen Build itinerary | Local dialog state | Preserve pending votes, accepted context, and results | None |
| Like, dislike, or undo | Local draft state only | Update pending votes; accepted ranking stays active | None |
| Generate / Update itinerary | `POST /api/agent/feedback` → `POST /agent/feedback` | Accept new context/results only on success | One interpretation call when votes exist |
| Manual Retry after failed generation | Resubmit the failed generation snapshot if its session is still current | Preserve accepted results and pending preferences until success | Explicit retry may invoke Gemini |
| Open editor without changing inputs | Local editor state; catalog lookups may occur | Preserve feedback | None |
| Actually change destination/history selections | Invalidate old session; next search starts a new one | Clear feedback and ignore old-session responses | None |

Opening **Build itinerary** is distinct from clicking **Generate / Update itinerary** inside the dialog. With no votes, explicit generation restores base ordering without calling Gemini. Clearing the last pending vote alone does not replace the last accepted ranking.

### Initial search and browsing

```mermaid
sequenceDiagram
    actor User
    participant UI as Next.js UI
    participant Proxy as Next.js routes
    participant API as FastAPI
    participant Service as Recommendation service
    User->>UI: Search destination and past places
    UI->>Proxy: GET /api/destinations/search and /api/places/search
    Proxy->>API: GET /destinations/search and /places/search
    API-->>UI: Catalog records and pagination offsets via proxy
    User->>UI: Find places
    UI->>Proxy: POST /api/recommendations
    Proxy->>API: POST /recommendations
    API->>Service: recommend(destination, history, optional bounds)
    Service-->>API: Up to ten ranked places
    API-->>UI: RecommendationResponse via proxy
    UI->>UI: Render sidebar and matching map pins
    User->>UI: Pan or zoom while browsing
    UI->>Proxy: POST /api/recommendations with bounds and accepted context
    Proxy->>API: POST /recommendations
    API->>Service: Validate session context and reuse accepted adjustments
    Service->>Service: Adjust full pool, then filter bounds and limit
    Service-->>API: Viewport results without Gemini
    API-->>UI: Updated places; votes and accepted adjustments remain
```

Existing recommendation request:

```json
{
  "tripworld_region_id": "Q35765",
  "visited_place_ids": ["a1-mamas", "a1-golf"]
}
```

Optional `bounds` narrows the selected destination. It is a map viewport filter, not distance tracking.

### Dialog feedback and explicit generation

```mermaid
sequenceDiagram
    actor User
    participant UI as Dialog and shared session state
    participant Proxy as Next.js /api/agent/feedback
    participant API as FastAPI /agent/feedback
    participant Service as Recommendation service
    participant Gemini
    User->>UI: Open Build itinerary
    UI->>UI: Show successful results and preserved votes
    User->>UI: Like, dislike, or undo
    UI->>UI: Update pending preferences locally
    User->>UI: Click Generate or Update itinerary
    UI->>Proxy: Session identity, current IDs, complete pending votes
    Proxy->>API: Forward generation snapshot
    API->>Service: Validate against full destination/session pool
    alt Votes require interpretation
        API->>Gemini: Votes and trusted place/category context
        Gemini-->>API: Structured adjustments
    else No votes
        API->>API: Use base ordering without Gemini
    end
    API->>API: Validate categories, finite bounded weights, session identity
    API->>Service: Apply adjustments and exclude accepted dislikes
    Service->>Service: Filter viewport and apply display limit
    Service-->>API: Grounded list and change summary
    API-->>UI: Results and reusable accepted context
    UI->>UI: Accept only for current session and generation revision
    User->>UI: Close or reopen dialog
    UI->>UI: Preserve pending votes, accepted context, and results
```

The existing payload fields remain a starting point for explicit generation:

```json
{
  "session_id": "browser-generated-session-id",
  "tripworld_region_id": "Q35765",
  "visited_place_ids": ["a1-mamas", "a1-golf"],
  "current_place_ids": ["a1-kyocera", "demo-market", "demo-garden", "a1-weekenders"],
  "feedback": [
    {"place_id": "demo-market", "vote": "like"},
    {"place_id": "a1-kyocera", "vote": "dislike"}
  ]
}
```

These examples use real destination IDs and sample POI IDs. Model integration must replace the sample POIs with matching canonical POI IDs.

Submit all pending votes only on explicit generation; an undone vote is omitted. A previously liked or disliked place may no longer be visible or in `current_place_ids`. Retain its vote and validate its ID against the full trusted destination/session pool, rather than the viewport. Reject duplicate votes/current IDs, foreign destinations, visited candidates, and genuinely ineligible IDs. Do not force an out-of-viewport liked place into viewport results.

Extend PR #14's request/response schemas with reusable accepted feedback context. Browsing requests carry that context (or a server-issued reference), not unaccepted pending votes. Use validated server-side state or integrity-protected context bound to the destination, canonical history, session generation, and candidate/model version. Never trust arbitrary client-supplied weights, metadata, or model scores. The implementation uses the signed context described below, with validation, expiration, and unambiguous reset without durable account storage.

Return existing `results` and `model_version`, plus `added_place_ids`, `removed_place_ids`, `update_summary`, and the accepted context/reference. Keep the last successful context if generation fails. `model_version` identifies the ranking source, not Gemini.

Recompute adjustments from stable base scores/order. Never compound already-adjusted ranks across retries or viewport refreshes. Apply accepted adjustments/dislike exclusions before bounds and the top-ten cutoff. Accepted dislikes must remain excluded after panning away and back. Pending edits do not affect accepted results until the next successful generation.

### Error and retry behavior

```mermaid
flowchart LR
    V[Pending local preferences] --> G[Explicit Generate, Update, or manual Retry]
    G --> R[Generation request]
    R --> OK{Valid provider response?}
    OK -- Yes --> APPLY[Accept context and results for current session/revision]
    OK -- No --> KEEP[Keep accepted results/context and pending votes]
    KEEP --> ERROR[Show error and Retry in dialog]
    ERROR --> R
```

No deterministic replacement for Gemini is provided when interpretation fails. Missing configuration, quota exhaustion, invalid provider output, and provider timeout return useful HTTP errors. Preserve accepted recommendations/context and pending preferences and allow explicit retry; disable automatic generation/mutation retries. Retry the failed generation snapshot only while its session remains current. If a single candidate pool is exhausted after valid feedback, a shorter successful response is expected, not an invented venue or provider fallback.

The existing Next.js proxy has a ten-second timeout. Keep Gemini's total timeout below it, and distinguish provider unavailability from invalid user requests. Request validation is 422; malformed provider output is 502; unavailable configuration/provider is 503; provider timeout is 504. Do not put API keys in browser environment variables or log full histories.

## UI integration and result ownership

Use the existing app palette and root theme tokens. Add the Build itinerary button above the ranked list and a shadcn Dialog containing the place cards and feedback controls. Reuse Button and ScrollArea; add Dialog, ToggleGroup, Badge, and Alert. The dialog has a fixed header/footer and a scrollable list, accessible title/description, focus restoration, and a mobile layout that stays within the viewport.

Separate these state concerns:

- **Session identity:** canonical destination ID, the actual visited-place ID set, and an explicit fresh-search generation counter. Include any other inputs that affect ranking. Bounds, dialog/editor visibility, typed search text, display labels, object identity, and selection order do not identify a new session.
- **Pending preferences:** local likes/dislikes/undo edits, including out-of-viewport places. They survive dialog and viewport changes. A response for an older vote draft must not silently overwrite newer pending edits.
- **Accepted feedback:** the last successfully generated adjustments/context and successful recommendation state. Continue using these during browsing even when newer pending edits exist.
- **Viewport state:** bounds and request ordering. Refresh only the visible result set while reusing accepted context. Never invoke Gemini or clear votes.
- **Request revisions:** track session generation, accepted-context/generation revision, and viewport sequence. Ignore old-session and superseded responses. A pre-generation unadjusted viewport response cannot overwrite newly accepted adjustments; an old viewport response cannot replace a newer viewport.

Compare actual committed destination/history IDs to decide whether inputs changed; normalize history as a unique set where selection order has no semantic meaning. Opening/closing the editor and typing into autocomplete do not reset feedback. With a separate draft editor, compare committed IDs when edits are applied rather than treating editor visibility as a change. Changed committed inputs invalidate old in-flight responses and clear pending/accepted feedback.

Explicit Find places/fresh search starts a new generation even for identical inputs. **Search whole destination** clears bounds only and preserves feedback. Closing/reopening the itinerary dialog preserves pending and accepted state; dialog unmounts must not own or discard it.

Render the latest successful results for the current session, accepted-context revision, and viewport. Keeping vote icons while displaying unadjusted recommendations is incorrect. Preserve the last successful list during errors/pending refreshes and retain manual retry. Empty visible results remain valid: preserve all votes and allow reopening the dialog to undo pending preferences or explicitly regenerate.

### Focused acceptance checks

1. Voting, undo, opening/closing the dialog, opening an unchanged editor, and pan/zoom make no Gemini calls.
2. Explicit Generate/Update (or manual Retry) with votes may invoke Gemini and establish accepted context on success. Pending edits do not change the accepted ranking before generation succeeds.
3. Pan/zoom preserves votes and accepted recommendation adjustments, including after closing the dialog.
4. Closing/reopening the dialog and opening an unchanged editor preserve feedback.
5. Actual destination/history changes or an explicit fresh search clear pending votes and accepted context. Reordered identical IDs or new object instances do not.
6. Out-of-viewport votes survive; accepted dislikes stay excluded when panning away and back.
7. Old-session generation/browsing responses, superseded viewport responses, and pre-generation unadjusted responses cannot overwrite current state.
8. Failed generation/viewport requests preserve successful state and pending edits; manual retry works only for a still-current session.

## Implementation and review order

1. Architecture documentation: this map of responsibilities and request flows.
2. Shared stub service: behavior-preserving extraction and contract coverage.
3. Feedback backend: explicit generation, full-pool validation, reusable accepted context, ranking adjustments, and provider/error tests.
4. Dialog and frontend wiring: pending voting, explicit Generate/Update, session/viewport separation, race protection, manual retry, and responsive checks.

Accounts/database persistence, live research, verified opening hours and exact route scheduling remain outside this stack. Conversational planning is described below. Review the original Stage 3 PRD as background; the narrower feedback-only scope above governs this implementation.

## Implemented service boundaries

`get_candidates` validates destination/history and returns the full pool. `rank_candidates` applies server-validated accepted adjustments and liked positions. `filter_viewport` applies bounds after ranking; the ten-result cutoff and `build_recommendations` follow. Destination validation is centralized here and uses the SQLite catalog for both browsing and feedback. Unknown regions return 422; valid regions without sample candidates return 503 until real serving is available.

The dialog has separate Generate/Update and Close controls. **Back to results** resumes an unchanged editor session; **Find places** starts fresh. Loading actions are disabled and show a spinner; reduced motion is supported. Pebble map markers preserve rank numbers and show hearts for accepted likes.

## API and accepted context (#14)

`POST /recommendations` retains destination/history/bounds and accepts optional `session_id` and `accepted_context`. A token-free browse needs no signing key or Gemini key. A contextual browse verifies the token and reuses its accepted adjustments without calling Gemini.

`POST /agent/feedback` remains the explicit generation endpoint. It accepts:

```json
{
  "session_id": "browser-generated-session-id",
  "tripworld_region_id": "Q35765",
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


## Conversational planner

The current **Build itinerary** dialog sends `POST /api/agent/chat` →
`POST /agent/chat`. The earlier flow tables above describe the retained vote-only API. The first
**Build itinerary** click automatically sends one starter request per session.
Subsequent dialog open/close, browsing and voting do not call the LLM. Closing
while planning lets the request continue; reopening shows the same pending or
completed plan. Initial failures require explicit Retry, including after reopening.

The request contains the same trip/session identity, `current_place_ids` and full
`feedback` snapshot as `/agent/feedback`, plus `message` (1–2,000 characters) and
optional `history` (up to 12 user/assistant messages, 2,000 characters each).
Chat always plans across the whole destination; it rejects non-null `bounds`.
The UI clears its viewport when sending. Changed trip inputs or a fresh search
clear conversation, draft text, votes and accepted context together.

The backend validates identity/IDs/signing configuration first, calculates exact
net category votes, and supplies up to 40 ranked eligible candidates plus all
explicit favorites to the LLM. Natural-language requests guide its selection from
that pool. This does not retrain the ranker or retrieve beyond the current pool.
Explicit dislikes are excluded; all explicit favorites must remain in a plan.
More than ten favorites returns 422, asking the user to remove a like.

Output is strictly validated: a title, assistant message, and 1–10 unique stops
with grounded place IDs, day 1–7, chronological Morning/Afternoon/Evening periods,
and descriptions of up to 320 characters. The separate assistant note is limited
to 240 characters; useful place detail belongs on each stop. Catalog names,
categories, coordinates and model explanations come from the server. Unknown IDs, duplicate stops, nonchronological
stops or missing favorites return 502; provider unavailability is 503 and timeout
is 504. An exhausted candidate pool returns an empty plan with guidance to undo a
dislike, without calling the LLM. Failure preserves the previous accepted plan.

The response extends `FeedbackResponse` with `title`, `message`, and `stops`.
Selected stop IDs are signed as `planned_place_ids` in the existing version-2
context; older tokens remain readable. `/recommendations` reuses that exact order,
then applies viewport bounds, without another LLM call. Undoing votes or sending
new instructions generates a new signed plan. The legacy no-vote endpoint now
preserves the served long-tail ordering instead of re-sorting raw scores.

Before the first plan returns, the dialog shows an indeterminate route/skeleton
loading state, without preview places, voting controls or a composer. It introduces
each place first; only then can the traveler vote and send refinement messages.
The bootstrap prompt is stored in conversation history but is not displayed as if
the traveler typed it. Loading motion respects reduced-motion preferences.

The dialog renders assistant text followed by place cards with category/locality,
a short AI-written description, map lookup, and Like/Dislike buttons. Preferences
are staged as rounded rectangular boxes above the composer. Send applies them;
new places after the first plan are marked **New addition**, and accepted likes
show **Favorite kept**. Plans are grouped into separate Day sections, with a
chronological vertical sequence and decorative blue curved dashed connectors
with arrows toward stops. Morning, Afternoon and Evening have distinct
theme-aware text/icon colors in addition to their labels. Header
buttons jump directly to a day. These connectors indicate sequence, not a verified
walking route. Short buddy notes remain visible; legacy notes over 240 characters
and earlier plans are collapsed by default.
Loading leaves the current plan readable; controls are disabled during submission. Manual Retry
resends the failed snapshot. Late responses for other sessions are ignored.

`AGENT_CHAT_TIMEOUT_S` defaults to 180 (maximum 240), independently of the retained
vote-only 8-second budget. The Next.js chat proxy waits up to 250 seconds and the
route declares `maxDuration=300`; production hosting may impose a lower limit.
Both configured Gemini and OpenAI-compatible providers support this endpoint.

Coordinates are included so the model can group nearby stops. Geography and
free-text constraints are prompt-guided, not guaranteed route optimization.
Descriptions are generated suggestions, with no live venue research. Opening
hours, prices, availability, travel times and walkability are not verified.

Validation: `tests/test_agent_chat.py` covers grounding, favorites, revisions,
signed browsing, input limits, provider failures and exhausted pools. The opt-in
`frontend` command `npm run test:e2e` uses real catalogs/ranking and explicitly
mocked chat replies to check one automatic first call, no preview cards, pending
reopen, desktop/mobile voting, history, additions, failures, retry snapshots,
fresh-session resets and stale responses. `tests/hybrid.e2e.cjs` is the optional
live-provider suite and requires the configured LLM.
