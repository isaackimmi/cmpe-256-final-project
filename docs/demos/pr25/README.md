# PR #25 recommender demos

These recordings use the production Next.js build with real TripWorld POIs and
an actual trained LightGBM LambdaRank model. The model is a locally reproduced
**diagnostic** of the PR's documented popularity/LightGBM experiment, version
`lgbm_planner_popularity_review_demo_v1`. They are not recordings of the Vercel
or Render deployments, nor production-quality approval of the model.

| Recording | Shows | Gemini behavior |
| --- | --- | --- |
| [Desktop model demo](desktop-model.mp4) | Kyoto real recommendations, signed itinerary with no votes, map browsing, New York rankings, and changed rankings after switching park history to museums/art. | No Gemini calls; no provider output is simulated. |
| [Mobile model demo](mobile-model.mp4) | Real catalog selection, model recommendations, history changes, itinerary dialog, and dark mode at a 390px touch viewport. | No Gemini calls; no provider output is simulated. |
| [Desktop feedback QA](desktop-feedback-simulated-gemini.mp4) | Pending votes, explicit Generate/Update, accepted exclusions, undo and browsing persistence. | The numerical model is real; the Gemini interpreter is simulated and labeled throughout. |
| [Mobile feedback QA](mobile-feedback-simulated-gemini.mp4) | Pending/accepted feedback, long labels, scrolling, dark mode, and dialog containment. | The numerical model is real; the Gemini interpreter is simulated and labeled throughout. |

The two model demos do not replace ranking responses with fixtures. They exercise
canonical POI IDs through the actual Next.js proxy and FastAPI service. Generate
with no votes does not require Gemini by design. Mobile uses viewport/touch
emulation, not a physical-phone recording. Videos contain no API keys or signed
context values. See [review, test results, and deployment limits](../../PR25_REVIEW.md).
