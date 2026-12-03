# TripWorld recommendation handoff

> Historical audit: the measurements and temporary paths below describe the original diagnostic run. The PR review changes feedback calibration, readiness, release installation, proxy timeouts, and memory representation. Use [the current backend setup](../../../backend/README.md#model-serving) and [PR review](../../../docs/PR25_REVIEW.md) for the updated operational contract. These reports do not provision model assets on another machine.


**Ready for a local diagnostic demo. Hold production release.** FastAPI loads the matching catalog and model once per worker, uses canonical POI IDs, serves up to 100 eligible candidates to Stage 2 and returns up to ten after feedback and bounds. The existing Next.js workflow keeps votes local until Generate or Update. Accepted weights are signed and reused for browsing. [Implementation](11_BACKEND_INTEGRATION_REPORT.md) · [Final validation](13_FINAL_VALIDATION_REPORT.md)

The reviewed tree is `model_integration` at base `e137ff7621da3f8008305b20b7b497a4dd1cc907` with local integration edits. Use the exact artifact paths, startup commands and real-ID smoke request in the deployment guide. A commit-only checkout lacks the working implementation. [How to run](15_DEPLOYMENT_GUIDE.md)

| Evidence status | Scope |
| --- | --- |
| Verified with real assets | Stage 1 `stage1-popularity-score`, Stage 2 `lgbm_planner_popularity_diagnostic_v1`, matched fold-0 Gold, and the released SQLite catalogs. The offline replay reproduced 8,880,988 rows, and 12,733 online feature rows and scores matched the sampled offline outputs. New York and Kyoto flows returned real hydrated places. The historical Two-Tower checkpoint and vectors passed a separate scoped retrieval check. |
| Verified with mock or synthetic inputs | Feedback success, failure recovery and stale browser responses used real ranking assets with an outbound Gemini mock or timed browser interception. The full suite passed 146 Python tests, 15 subtests, eight frontend unit tests and 37 browser checkpoints. |
| Implemented and unverified | Live Gemini interpretation, provider latency and quota, multi-instance behavior and public deployment readiness. |
| Blocked | A qualified production model pair and prediction-time quality result. The diagnostic Stage 2 NDCG@10 was 0.26476 against Stage 1's 0.26980. Empty history works in the ML adapter, the UI prevents submission, and the API returns 422. The current 512 MB Render plan is below the measured 1,302 MiB peak RSS. [Model findings](13_FINAL_VALIDATION_REPORT.md#offline-evaluation-with-real-data) · [Capacity](14_PERFORMANCE_BENCHMARK.md) |

## Owners and release checks

| Owner | Handoff |
| --- | --- |
| Person 1, POI data | Publish the approved catalog, selectable-history policy and point-in-time Gold exports. Verify a stable region/POI key mapping and decide how to handle duplicate source entities. The audit saw two Empire State Building IDs in one top ten. |
| Person 2, retrieval | Provide an outer-fold-safe, cross-fitted Stage 1 handoff, including aligned IDs, stats and neural assets if selected. Fitting rows currently carry their own target contribution in exported popularity scores. |
| Person 3, ranking | Re-evaluate after time-censoring histories and priors and cross-fitting retrieval features. Include planner-selectable, sparse and cold history. Ship a manifest-matched ranker that clears the team's agreed quality gate against the selected Stage 1. |
| Person 4, frontend | Decide and verify the no-history entry flow. Review the real seed POIs, browser changes, and the approved request context for any hybrid release. |
| Backend/deployment owner | Provision trusted versioned artifacts, a shared signing key, a real-inference readiness probe, a rate/size policy, and capacity for one worker. The measured staging starting point is at least 2 GiB RAM and two CPU cores. Verify live Gemini and the full proxy path before launch. |

The audit added four reports for review. The integration and evidence remain local. [Final audit and commands](13_FINAL_VALIDATION_REPORT.md) · [Deployment guide](15_DEPLOYMENT_GUIDE.md)
