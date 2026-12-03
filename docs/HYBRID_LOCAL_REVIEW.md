# Verified local hybrid integration — PR #28

> **Update:** the models behind this integration have been retrained for
> personalized, long-tail recommendations. Results, choices, and reproduction are
> in [LONGTAIL_V2.md](LONGTAIL_V2.md). The quality table below describes the
> original PR #28 model.

The app now runs the existing saved Two-Tower model, semantic place similarity,
popularity retrieval, and a matching LightGBM ranker locally. Numerical responses
in the desktop/mobile demos are real. Deployment is unchanged. This PR is stacked
on PR #25 (`model_integration`), assigned to isaackimmi, and must not be merged yet.

## What was built

- Encoded all 687,173 matching POIs into 384-dimensional semantic vectors using
  BAAI/bge-small-en-v1.5 revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`.
- Reused the repository's frozen Two-Tower checkpoint byte-for-byte:
  SHA-256 `8dfd8141345f0b3d109eaa779735d3bcb5acf12ffa9a262c516a42c5638e038d`.
  The architecture, weights, and fusion settings were not changed.
- Exported 995,888 live-retriever candidate rows for 10,000 sampled trips
  (2,000 per fold). No sampled trip was skipped for an empty candidate pool.
- Fit the existing LightGBM pipeline on matching hybrid candidates: 6,939
  informative training trips / 690,568 rows from folds 1–4, with all 22 original
  features. This is a new matching ranking fit, not the old popularity model
  renamed as hybrid. Two-Tower was not retrained.
- Served `lgbm_hybrid_local_v1` / `hybrid-two-tower-rrf-local-v1` across all
  1,165 app destinations, with 522,169 eligible recommendation POIs. History
  embeddings retain the wider POI set.

Month and home region come from explicit shadcn controls. Both reach inference,
readiness, request identity, and signed feedback scope. Home lookup also covers
the eight recorded home regions outside the destination catalog; all 723
recorded home regions are searchable without creating unsupported destinations.

## Checks

- Python: **176 passed, 1 skipped, 17 subtests passed**. This run included the
  full generated hybrid assets, real API requests, old popularity integration,
  and offline/live parity. The skip is an older optional asset probe.
- Frontend: **10 passed**; production build and TypeScript passed.
- Actual hybrid browser run: **13 desktop/mobile checkpoints passed**, including
  real month/home forwarding, changed histories, context reuse on map zoom,
  unchanged editor/dialog persistence, new sessions after input changes, and
  viewport containment. Desktop 1440×900; mobile 390×844 including dark mode.
- Same-length park and museum histories changed both candidate membership and
  top-ten rankings. History order/duplicates did not change results. Five real
  held-out trips matched their offline candidate IDs and raw ranking scores.
- The bundle was extracted into a fresh directory: all 12 file hashes verified,
  trained readiness passed, and a real request returned 100 scored candidates.
- Invalid month/home requests returned 422. A 500-place history succeeded and
  excluded visited places; 501 entries were rejected.

| Concurrent requests | Requests | Errors | Median | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 48 | 0 | 0.90 s | 1.65 s | 2.45 s |
| 4 | 48 | 0 | 2.00 s | 2.77 s | 3.14 s |
| 8 | 48 | 0 | 5.56 s | 9.32 s | 10.65 s |

The stress run alternated destinations, histories, and months and compared each
response to its isolated reference. It used one CPU API worker while browser
recording and artifact work were also running. These are local observations,
not production capacity guarantees. Peak observed API resident memory was about
2.9 GiB; the test machine had 17 GiB RAM. No GPU was used.

## Quality result — improvement is not established

All three methods used the same 2,000 sampled fold-0 retrospective holdout trips.

| Method | NDCG@10 | Recall@10 | Recall@100 |
| --- | ---: | ---: | ---: |
| Popularity | 0.27848 | 0.35278 | 0.68054 |
| Hybrid retrieval | 0.21487 | 0.27251 | 0.63476 |
| Hybrid + LightGBM | 0.26942 | 0.34590 | 0.63476 |

LightGBM improves the ordering of hybrid candidates, but this complete hybrid
run scores below popularity on this sample. Do not present it as a quality
upgrade. The historical Two-Tower checkpoint lacks original input-hash
provenance; this is a retrospective diagnostic, not proof of pre-trip
performance or a production-approved model. Improving model quality is separate
from wiring the existing model into the app.

## Bugs addressed and remaining limits

Fixed missing month/home inputs, readiness probes with missing hybrid context,
fold-specific statistics loading, stale/session scope for the added fields,
extra target regions incompatible with the app catalog, and missing home-only
regions in the picker. The month selector's theme background and home-search
cancel focus were also checked.

A material source-data bug remains: default Kyoto results include Malaysian
venues tagged `region_id=Q35765` / `city_name=Osaka`. For example,
`foursquare:4dc3fe4dd164eb9c9fc95bc0` (Pasar Karat • Bazar JB) has coordinates
1.457560, 103.764589; `foursquare:59117d9d7564f7293034a7d5` (IKEA Tebrau)
has coordinates 1.552037, 103.798834. Angsana Johor Bahru Mall
(`foursquare:4e1c173eaeb75875fbc08b92`) is also mislabeled as a bridge. These
are observed in the matching Gold POIs and real UI output, not invented by
Gemini. The videos retain the problem. Correct source-region/category mappings
and rebuild matched artifacts before treating these results as reliable; no
silent coordinate filter was added to change the existing model contract.

The key-free offline map has detailed basemaps for Kyoto/London and a coarse
world map elsewhere; New York model results and pins work, but street detail
requires a map provider. Source data can contain duplicate venue records with
different IDs. No live Gemini key was available: demos use explicit generation
with no votes, which requires no provider call. Existing feedback/provider tests
remain covered; these videos do not demonstrate live Gemini interpretation.

## Portable files and recordings

[Desktop/mobile videos](demos/hybrid/README.md) are committed with this PR.
The reproducible build, evaluation, stress, and packaging commands are in
[LOCAL_HYBRID.md](LOCAL_HYBRID.md).

The verified portable archive is saved on the task computer at
`/workspace/artifacts/hybrid-local/tripworld-hybrid-local-v1.tar.gz`, with
`.sha256` and `.manifest.json` sidecars. Size: **1,133,389,370 bytes**.
SHA-256: `22a700ec199a6d580bd7b8e3cc083a74f554f1c5abff5a7f4088e4e39730e13b`.
It includes inference files/catalogs, runtime inventory, and upstream provenance;
raw trip/user tables, labels, secrets, and session tokens are excluded.

GitHub release-asset upload returned **401 Bad credentials**. No remote bundle
asset is claimed or linked; the empty draft release was removed. The code,
recordings, and setup instructions are pushed, and the large artifact remains
local. It is not part of regular Git or the existing Render installer.
