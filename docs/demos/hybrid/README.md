# Real local hybrid recordings

- [Desktop — 57 seconds](desktop-model.mp4), 1440×900 app viewport.
- [Mobile — 68 seconds](mobile-model.mp4), 390×844 app viewport, including dark mode.

Both recordings use the real local `lgbm_hybrid_local_v1` ranker and
`hybrid-two-tower-rrf-local-v1` retriever through Next.js → FastAPI. No numerical
responses are mocked. A separate title band was added outside the app viewport;
playback speed is unchanged. Both MP4 files were fully decoded after encoding.

They show month/home input, recommendations, explicit itinerary generation with
no votes, unchanged editor/dialog persistence, input changes, and different
rankings for park versus museum histories. The desktop also exercises map zoom
without another generation request. The run passed 13 integration checkpoints.
No-vote generation requires no Gemini call; this is not a live Gemini demo.

**Visible data bug:** the default Kyoto demo can recommend Malaysian venues
because source POIs carry the Osaka region ID. For example, Pasar Karat • Bazar JB
and IKEA Tebrau have Malaysian coordinates but `region_id=Q35765`,
`city_name=Osaka`. The source also labels Angsana Johor Bahru Mall as a bridge.
These findings are preserved in the videos and detailed in
[the review](../../HYBRID_LOCAL_REVIEW.md). New York also uses the coarse offline
world basemap, so street detail is absent. This is functional integration
verification, not a claim that the source data or model quality is production ready.

`history.json` contains public POI IDs/names used for repeatable local checks.
Run `frontend/tests/hybrid.e2e.cjs` with `QA_RECORD_DEMO=1` to reproduce the
recordings against a real loaded model; see [setup](../../LOCAL_HYBRID.md).
