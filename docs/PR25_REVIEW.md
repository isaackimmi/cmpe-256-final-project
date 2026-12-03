# PR #25 integration review

The HTTP integration is functional with a matched, trained bundle. Production
release is still gated on provisioning an approved bundle, adequate Render
memory, model quality, and live Gemini verification. This review does not merge
or deploy the PR.

## Findings and fixes

| Finding | Change and evidence |
| --- | --- |
| A green `/health` did not prove model loading/inference. | Added `/ready` and `/api/ready`; a real trained prediction must succeed. Missing or broken models return 503. Render uses this readiness check. |
| Deployment installed autocomplete but not the model or its features. | Added a package command and checksum-pinned HTTPS installer for the existing trained run and matching Gold files. Safe member allowlisting, bounded extraction, atomic version selection, verified cache reuse, and explicit custom-path support. No model is trained during deployment. |
| Feedback used a fixed three-rank shift independent of score confidence. | Calibrate against the current pool's raw model score spread (retrieval scores for cold history). Bound each category adjustment to a quarter of the interquartile spread, with range/tie handling. Preserve exclusions, liked anchors, base scores, bounds, and final top ten. Tests verify invariance to score-unit changes. |
| A measured 32.79-second Render cold-start response exceeded the 10-second proxy budget. | Browsing/catalog/readiness calls allow 45 seconds; route execution budget is 60 seconds. Generation retains its existing 10-second proxy/8-second provider limits and manual retry policy. Timeouts return retryable 504 with a useful message. |
| In-memory POIs duplicated Python strings and ID sets. | Use compact Arrow columns, one native hash index per table for fast request lookups, and avoid an additional full POI-ID set. The selected bundle still needs more RAM than the free Render plan. |
| HTTP history arrays were unbounded. | Limit a request to 500 IDs of at most 256 characters, rejecting oversized inputs before scoring. |
| Real-asset tests assumed exact temporary-checkpoint outputs. | Make the expected model version configurable and verify hydration, personalization, stable request isolation, real finite scores, and Stage 1 parity independently of a particular top venue. |
| Provider-output failures lacked focused coverage. | Added checks for invalid JSON, unexpected/duplicate/missing categories, out-of-range/NaN weights, timeout, and connection failure. |

The existing explicit-generation contract remains: votes stay local until an
explicit Generate/Update; accepted feedback survives pan/zoom, dialog reopening,
and an unchanged editor. Actual destination/history changes or a fresh search
reset the session. Out-of-view votes persist and old responses cannot replace a
new session. Browsing never invokes Gemini.

## Verification

- Full configured Python run: **161 passed, 2 skipped, 15 subtests passed**.
  Skips cover optional Torch/historical hybrid retrieval assets, outside the
  popularity + LightGBM path exercised here.
- Frontend: **10 tests passed**, TypeScript/production build passed.
- Browser edge/offscreen/race checks: **27 checkpoints passed** with real ranking
  assets. The outbound Gemini interpreter was simulated for these checks; timing
  and error interceptions are explicitly identified in the test driver.
- Additional desktop/mobile feedback demos passed, including long Undo labels,
  dialog scrolling, dark mode, and map/sidebar agreement. Their videos are
  explicitly labeled **Gemini simulated**.
- Real bundle round trip passed: package, archive-hash verification, safe install,
  offline reuse, strict model/data loading, and trained inference readiness.
- `/ready` reported `lgbm_planner_popularity_review_demo_v1`, retrieval
  `stage1-popularity-score`, and **1,165 supported destinations**.
- Eight local warm serial requests measured **0.464 s median / 0.828 s maximum**
  while other QA was running. One worker measured **1,085 MiB peak RSS** and
  **704 MiB RSS** after requests. This is a local smoke benchmark, not a production
  capacity or high-concurrency certification.
- MP4s were visually inspected and fully decoded after export. No keys or signed
  tokens are shown. `git diff --check` passed.

## Demo provenance

[Videos and recording notes](demos/pr25/README.md).

The original diagnostic checkpoint described in the PR was only referenced by
paths on the teammate's machine; it was absent from this workspace and GitHub
releases. To exercise the real integration, the reviewer reproduced the documented
popularity/LambdaRank diagnostic using the cached pinned TripWorld release and
the PR's unchanged trainer. It fit 300 trees on **35,847 training trips /
3,567,008 rows**, with 40,000 trips sampled before positive/negative-pair filtering.
The unavailable planner fields `dest_month` and `user_prior_travel_cat_visits`
were excluded as documented. Model version:
`lgbm_planner_popularity_review_demo_v1`.

The model and feature files are not checked into this PR. Their run manifest
records the dataset revision and exact input/output hashes. The locally packaged
archive SHA-256 is
`65cecc30baf0a6ad17110be949e3b6ed82a8d0fbe14e314a301825ac48984c3d`.
It is a diagnostic demo artifact, not a silently substituted production release.

## Remaining release decisions and observed limitations

1. **Provision the approved artifact:** publish a matched bundle, then configure
   `TRIPWORLD_MODEL_BUNDLE_URL` and `TRIPWORLD_MODEL_BUNDLE_SHA256` (or explicit run
   and Gold directories). The current automatic package path supports the
   planner-compatible popularity/LightGBM setup; hybrid assets and request
   context remain a separate integration.
2. **Render capacity:** the Blueprint retains `plan: free`; no paid change was
   authorized. The measured memory exceeds its 512 MiB allocation. Select and
   verify adequate capacity before model deployment; 2 GiB is a practical staging
   starting point, not a performance guarantee.
3. **Model quality:** the original report's diagnostic Stage 2 was below the
   Stage 1 baseline and had prediction-time/cross-fitting limitations. Functional
   API/UI success does not resolve those research findings. The reproduced run
   here is not evidence of production-quality lift.
4. **Live Gemini:** no live Gemini key was available locally. Successful changed-
   vote interpretation was simulated in QA; provider failure handling was tested.
   Verify the real key/model/quota and full proxy latency on the deployed service.
5. **Global basemap detail:** without Mapbox, the built-in offline preview has
   detailed Kyoto/London maps but only a coarse world outline for other cities.
   New York pins and recommendations work, but the fallback lacks street detail.
   This is an existing map-mode limitation, not a scoring failure.
6. **Duplicate source venues:** upstream data can contain distinct IDs for the
   same landmark. No fuzzy ID merging or data-cleaning change was introduced.
7. **Public deployment:** the user is deploying Vercel separately. These recordings
   use the local production Next.js build and local model API; they do not claim
   that Render or Vercel has been updated.
