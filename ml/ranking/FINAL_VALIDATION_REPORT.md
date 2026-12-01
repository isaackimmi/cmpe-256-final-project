# Stage 2 ranking final validation

**Readiness.** Ready for a controlled course demonstration using the saved popularity export and the ranking CLI. The isolated planner bridge passed all five scenarios. The checked-in web application still serves fixtures. Production readiness depends on live retrieval and catalog integration, stronger input safeguards, and a point-in-time benchmark.

The audit reviewed the implementation in the working tree on `feature/stage2-ranking` at base revision `6c07294`. It used the saved TripWorld release `254f142dfef42104783754019f7b7f4cfbf8d9a8`, real Gold catalog, actual Stage 1 popularity export, and saved `lgbm_popularity_v2` model. The full metric run re-evaluated the saved predictions with the official evaluator. The tests also exercised fresh model training and loading on synthetic fixtures. The matching full hybrid export was unavailable. [Ranking runbook](README.md) · [Integration contract](RANKING_INTEGRATION_CONTRACT.md)

## Executed checks

| Check | Actual result |
| --- | --- |
| Ranking, benchmark and shared ML suites | **61 passed, 0 skipped**. The three real Gold checks ran against the saved snapshot. |
| Backend contract suite | **2 passed**, including four passing subtests. Starlette emitted an `httpx` deprecation warning. |
| Frontend retry suite | **6 pass results**, including four subtests. Node emitted a module-type warning. |
| Actual app through the Next.js proxy | The fixture request returned HTTP 200 and `stub-v1`. A canonical NYC ID and an empty history request each returned HTTP 422. |
| Isolated ranking bridge through the same Next.js proxy | **5 of 5** HTTP 200 responses exactly matched direct adapter output. The bridge passed requests to a real ranker and used a frozen Stage 1 pool. It allowed empty history, preserved the three optional personalization fields, and widened the model version to a string. |
| Score capture and ordering checks | All candidate rows, winners, and sorting keys were observed from the real request scorer. An independent sort reproduced all five Top 10 lists. |
| Real archived history parity | For the original Gold history on trip 2471, offline and request-time inference agreed on the same ten POI IDs and scores within an absolute tolerance of `1e-7`. |

## Real fold-0 metrics

The benchmark verified the saved manifests and reran the official evaluator on 89,201 holdout trips and 8,880,988 popularity candidates. Each LambdaRank run sampled 10,000 whole training trips and fitted the 8,915 trips with both a positive and negative candidate.

| Same candidate pool | NDCG@10 | Recall@10 | Recall@100 | MRR@10 |
| --- | ---: | ---: | ---: | ---: |
| Stage 1 popularity | **0.26980** | 0.35062 | 0.69000 | **0.33193** |
| LambdaRank with history | 0.26860 | **0.35170** | 0.69000 | 0.33076 |
| LambdaRank without history features | 0.25775 | 0.33959 | 0.69000 | 0.31715 |

History features improved NDCG@10 by **0.01085** within LambdaRank. The history-aware ranker gave up **0.00120 NDCG@10** and gained **0.00108 Recall@10** versus Stage 1. Keep Stage 1 as the demo default when early ranking quality is the deciding metric. The single retrospective fold provides no uncertainty estimate or prospective claim. Recall@100 is identical because each method sees the same pool. [Benchmark entry point](benchmark.py) · [Official evaluator](../evaluate.py)

## Five request demonstrations

The first four cases share the exact same 100-candidate NYC popularity pool from archived trip 2471. The first three use **synthetic traveler profiles** built from real London catalog places. Their selected histories are constructed examples. The fifth case uses deliberately corrupted copies of a few rows from the real pool. Place names, categories, and coordinates are from the archived Gold snapshot.

The live HTTP result has no score field. For this audit, a temporary wrapper captured the actual ranked frame just before response formatting, with no change to ranking. A model score is a raw LightGBM score. Higher values win within the same preference tier, and POI ID breaks ties. The fallback uses an ordered tuple with no scalar score. In the cold case its first two keys, explicit preference and history affinity, are both zero, so the table shows the remaining numeric keys in priority order.

### Nature and outdoors

**Input.** NYC (`Q60`), June (`dest_month=6`), `lgbm_popularity_v2`.
London (`Q84`) is the mock home region. Past visits used in the request:

- St James's Park (`schema:Park`, `foursquare:4ac518cdf964a520f2a520e3`)
- Kensington Gardens (`schema:Park`, `foursquare:4b7ffcd1f964a520e94830e3`)
- Gunnersbury Park (`schema:Park`, `foursquare:4d52bfb4e02754813108b8b6`)

Preferred categories are `schema:Park`, `schema:Beach`.

| Rank | Place | Gold category | Raw model score | Explanation |
| ---: | --- | --- | ---: | --- |
| 1 | Central Park | Park | 0.92409 | Matches a category you selected. |
| 2 | High Line | Park | -1.79335 | Matches a category you selected. |
| 3 | The Battery | Park | -2.05239 | Matches a category you selected. |
| 4 | W 42nd St & Bryant Pk | Park | -2.10760 | Matches a category you selected. |
| 5 | Washington Square Park | Park | -3.44567 | Matches a category you selected. |
| 6 | Union Square Park | Park | -3.46272 | Matches a category you selected. |
| 7 | Madison Square Park | Park | -3.48554 | Matches a category you selected. |
| 8 | Brooklyn Bridge Park | Park | -3.50167 | Matches a category you selected. |
| 9 | City Hall Park | Park | -3.55402 | Matches a category you selected. |
| 10 | Coney Island Beach | Beach | -3.73305 | Matches a category you selected. |

10/10 matched an explicitly requested category. With explicit categories removed, the top result was **Central Park**. The score-only and reported Top 10 shared 2/10 POIs.

### Museums and historical attractions

**Input.** NYC (`Q60`), June (`dest_month=6`), `lgbm_popularity_v2`.
London (`Q84`) is the mock home region. Past visits used in the request:

- The British Museum (`schema:Museum`, `foursquare:4ac518d2f964a5203da720e3`)
- Madame Tussauds London (`schema:Museum`, `foursquare:4ac518cef964a520fca520e3`)
- Buckingham Palace (`schema:LandmarksOrHistoricalBuildings`, `foursquare:4c6a984d8e7c0f47d388e20f`)

Preferred categories are `schema:Museum`, `schema:LandmarksOrHistoricalBuildings`.

| Rank | Place | Gold category | Raw model score | Explanation |
| ---: | --- | --- | ---: | --- |
| 1 | The Metropolitan Museum of Art | Museum | -0.47597 | Matches a category you selected. |
| 2 | The Museum of Modern Art | Museum | -0.85808 | Matches a category you selected. |
| 3 | American Museum of Natural History | Museum | -1.54489 | Matches a category you selected. |
| 4 | Statue of Liberty | Landmarks Or Historical Buildings | -1.56271 | Matches a category you selected. |
| 5 | 9/11 Memorial & Museum | Landmarks Or Historical Buildings | -1.68710 | Matches a category you selected. |
| 6 | Solomon R. Guggenheim Museum | Museum | -2.06069 | Matches a category you selected. |
| 7 | Strawberry Fields | Landmarks Or Historical Buildings | -2.85827 | Matches a category you selected. |
| 8 | Intrepid Museum | Museum | -2.91327 | Matches a category you selected. |
| 9 | 9/11 Memorial & Museum | Landmarks Or Historical Buildings | -3.04355 | Matches a category you selected. |
| 10 | Ellis Island National Museum of Immigration | Museum | -3.10122 | Matches a category you selected. |

10/10 matched an explicitly requested category. With explicit categories removed, the top result was **Times Square**. The score-only and reported Top 10 shared 4/10 POIs.

### Food and shopping

**Input.** NYC (`Q60`), June (`dest_month=6`), `lgbm_popularity_v2`.
London (`Q84`) is the mock home region. Past visits used in the request:

- Dishoom (`schema:Restaurant`, `foursquare:4c31c371a0ced13a150d146e`)
- Harrods (`schema:DepartmentStore`, `foursquare:4abf8c03f964a520079120e3`)
- Burlington Arcade (`schema:ShoppingCenter`, `foursquare:4ac518d1f964a520faa620e3`)

Preferred categories are `schema:Restaurant`, `schema:FoodEstablishment`, `schema:DepartmentStore`, `schema:ShoppingCenter`, `schema:Store`.

| Rank | Place | Gold category | Raw model score | Explanation |
| ---: | --- | --- | ---: | --- |
| 1 | Macy's | Department Store | -1.77925 | Matches a category you selected. |
| 2 | burger joint | Food Establishment | -2.56701 | Matches a category you selected. |
| 3 | Katz's Delicatessen | Food Establishment | -2.59459 | Matches a category you selected. |
| 4 | Chelsea Market | Store | -2.63215 | Matches a category you selected. |
| 5 | Saks Fifth Avenue | Department Store | -2.75600 | Matches a category you selected. |
| 6 | Nintendo NEW YORK | Store | -2.87544 | Matches a category you selected. |
| 7 | Balthazar | Restaurant | -3.13383 | Matches a category you selected. |
| 8 | American Museum of Natural History | Store | -3.31163 | Matches a category you selected. |
| 9 | Grimaldi's Pizzeria | Food Establishment | -3.38753 | Matches a category you selected. |
| 10 | Century 21 NYC | Department Store | -3.41818 | Matches a category you selected. |

10/10 matched an explicitly requested category. With explicit categories removed, the top result was **Times Square**. The score-only and reported Top 10 shared 1/10 POIs.

### New traveler with no history

**Input.** NYC (`Q60`), June (`dest_month=6`), `stage2-fallback-v1`.
Past visits are `[]`. No explicit category or home region was supplied.

| Rank | Place | Gold category | Tourist visits / reviews / Stage 1 | Explanation |
| ---: | --- | --- | ---: | --- |
| 1 | Times Square | Civic Structure | 94/241258/94.66668 | Selected from places in this destination. |
| 2 | Central Park | Park | 60/0/60.03980 | Selected from places in this destination. |
| 3 | The Metropolitan Museum of Art | Museum | 40/92874/40.61995 | Selected from places in this destination. |
| 4 | The Museum of Modern Art | Museum | 31/58965/31.59524 | Selected from places in this destination. |
| 5 | Rockefeller Center | Civic Structure | 29/200641/29.65746 | Selected from places in this destination. |
| 6 | Brooklyn Bridge | Bridge | 27/91773/27.61935 | Selected from places in this destination. |
| 7 | Empire State Building | Civic Structure | 26/126548/26.63442 | Selected from places in this destination. |
| 8 | American Museum of Natural History | Museum | 25/24184/25.55067 | Selected from places in this destination. |
| 9 | Chelsea Market | Store | 22/51655/22.58862 | Selected from places in this destination. |
| 10 | Madison Square Garden | Stadium Or Arena | 21/34298/21.56914 | Selected from places in this destination. |

### Museum and history traveler with incomplete candidate rows

**Input.** NYC (`Q60`), June (`dest_month=6`), `lgbm_popularity_v2`.
London (`Q84`) is the mock home region. Past visits used in the request:

- The British Museum (`schema:Museum`, `foursquare:4ac518d2f964a5203da720e3`)
- Madame Tussauds London (`schema:Museum`, `foursquare:4ac518cef964a520fca520e3`)
- Buckingham Palace (`schema:LandmarksOrHistoricalBuildings`, `foursquare:4c6a984d8e7c0f47d388e20f`)

Preferred categories are `schema:Museum`, `schema:LandmarksOrHistoricalBuildings`.
Injected changes to the actual candidate pool. Cleared the score and reported region for **The Metropolitan Museum of Art**, and the rank for **The Museum of Modern Art**. Added one duplicate and three unusable IDs (null, unknown, and outside NYC). All 100 unique NYC candidates reached scoring.

| Rank | Place | Gold category | Raw model score | Explanation |
| ---: | --- | --- | ---: | --- |
| 1 | The Museum of Modern Art | Museum | -0.28479 | Matches a category you selected. |
| 2 | American Museum of Natural History | Museum | -1.54489 | Matches a category you selected. |
| 3 | Statue of Liberty | Landmarks Or Historical Buildings | -1.56271 | Matches a category you selected. |
| 4 | 9/11 Memorial & Museum | Landmarks Or Historical Buildings | -1.68710 | Matches a category you selected. |
| 5 | Solomon R. Guggenheim Museum | Museum | -2.06069 | Matches a category you selected. |
| 6 | Strawberry Fields | Landmarks Or Historical Buildings | -2.85827 | Matches a category you selected. |
| 7 | Intrepid Museum | Museum | -2.91327 | Matches a category you selected. |
| 8 | 9/11 Memorial & Museum | Landmarks Or Historical Buildings | -3.04355 | Matches a category you selected. |
| 9 | Ellis Island National Museum of Immigration | Museum | -3.10122 | Matches a category you selected. |
| 10 | The Met Cloisters | Museum | -3.61158 | Matches a category you selected. |

### Cross-checks

All five requests returned ten distinct eligible NYC POIs with consecutive ranks, finite coordinates and an explanation. Each response was unchanged by a seeded input shuffle. An independent sort over the complete model score vector or fallback key reproduced each result.

| Profile | Top 1 without explicit preferences | Categories matching theme in score-only Top 10 |
| --- | --- | ---: |
| nature | Central Park | 2/10 |
| culture | Times Square | 4/10 |
| food_shopping | Times Square | 1/10 |

Missing inputs changed the museum scores:

- The Metropolitan Museum of Art: -0.47597 → -5.55673
- The Museum of Modern Art: -0.85808 → -0.28479

The archived trip with the original Gold history matched offline inference for all ten IDs and scores (absolute tolerance 1e-7). With explicit nature categories removed, Central Park returned the model-derived reason “Your past visits include this type of place.” For that list, feature contributions plus bias reconstructed all ten raw scores, with a maximum absolute error of 1.61e-14.

## Findings and release checks

| Severity | Finding and evidence | Release check |
| --- | --- | --- |
| Blocker for the planner | The actual route resolves fixture IDs and returns fixture order. NYC `Q60` and an empty visit list both returned 422 through Next.js. The FastAPI request model drops `preferred_categories`, `dest_month`, and `home_region_id`. The response model permits only `stub-v1`. The frontend also requires at least one past place and does not render the explanation field in its results list. | Route canonical catalog lookups and live Stage 1 output to the request adapter. Agree on the cold-start and preference request fields, allow real model versions, and verify the visible result with an end-to-end test. [FastAPI route](../../backend/routes/recommendations.py#L9) · [Schemas](../../backend/schemas/recommendations.py#L27) · [Planner](../../frontend/app/page.tsx#L43) · [Result list](../../frontend/components/TripResults.tsx#L88) |
| High for offline consumers | With a real NYC candidate and a real London candidate relabeled as the same trip, I omitted the optional `dest_region_id` column. Offline inference returned both regions and ranked the London candidate first. The request adapter returned the NYC candidate only. | Require an authoritative destination for offline inference, either in validated request/trip metadata or by enforcing a consistent supplied region. Add a mixed-region regression test. [Candidate validation](features.py#L137) · [Offline inference](inference.py#L93) · [Request filtering](serving.py#L238) |
| High for result quality | Culture and missing-data results show two `9/11 Memorial & Museum` records under distinct Foursquare IDs, about 37 m apart. The food list also shows an `American Museum of Natural History` record with a gift-shop Foursquare category and the museum display name. POI ID uniqueness and exact category matching passed. Place identity and readable labeling still need catalog work. | Establish owner-approved canonical entities or nested venue labels, deduplicate equivalent places, and keep genuine distinct venues. Use a regression case based on the two memorial records. [Rank key](inference.py#L82) · [Display mapping](serving.py#L131) |
| High for measurement | Person 2's hybrid workspace still expects the shared stats filename and uses a raw popularity tie-break. The full hybrid file was unavailable. Person 1's published history can include visits at or after the destination start. The trainer removes each user's own direct tourist count, but supplied retrieval scores, derived priors and visit availability still depend on upstream provenance. | Rebuild fold-matched hybrid bundles, generate out-of-fold supervised retrieval features and priors, and score a point-in-time holdout with history available before the request. [Two-Tower stats loader](../retrieval/two_tower.py#L268) · [Hybrid popularity](../retrieval/hybrid_retriever.py#L47) · [History audit](../../notebooks/tripworld_eda.ipynb) |
| Medium for fallback reliability | A one-byte malformed joblib containing `!` raised an uncaught `KeyError(33)` from `from_gold()`. The checked-in legacy joblib followed the fallback path and reported a feature-schema mismatch. The automated malformed-model case covers a different byte sequence. | Validate the trusted artifact at startup and handle the joblib decoder's bad-file error modes at the load boundary. Add a regression for the uncaught case. [Model loader](inference.py#L33) · [Startup fallback](serving.py#L165) |
| Medium for serving inputs | Missing Stage 1 values yielded finite scores but sharply altered the museum ranking, including a higher score when the original MoMA rank became missing. The trained model scored it as configured. A default route receiving systematically incomplete retrieval features could behave differently from the test distribution. | Track missing primary signals and test when to use the fallback. Contract live request filters, candidate provenance, retrieval mode, and how bounded retrieval refills. [Sanitizer](serving.py#L89) · [Model/fallback selection](serving.py#L277) |
| Limitation of the preference policy | Exact category selection drives much of the visible differentiation. With history alone, only 2/10 nature, 4/10 culture, and 1/10 food/shopping rows matched the chosen themes. The fixed preference tier can promote a preferred item with a much lower model score. Candidate availability and catalog categories limit the behavior. | Evaluate preference relevance and variety against matched candidate pools. Record separately what the learned model moved and what the explicit category rule promoted. [Ranking policy](serving.py#L277) |

## Walkthrough for your presentation

1. **Start with the handoff.** Person 2 gives Stage 2 a trip and up to 100 destination candidates. Stage 2 can reorder and filter that pool. It cannot recommend a place that never reached the pool. Point to the fixed NYC export in the demo and then to the input validation. [Candidate audit](features.py#L137)
2. **Explain one row and one query.** One row is a candidate POI for a trip. The query is the trip, so LambdaRank compares places for the same traveler and destination. The feature matrix joins Stage 1 score and rank, month, past-city and past-POI counts, POI statistics, and category taste. Optional hybrid signals are separate from the Stage 1 fusion score. [Feature assembly](features.py#L235)
3. **Explain how learning works.** Gold labels a candidate positive if it was observed on that trip. Other candidates are treated as unobserved negatives. The trainer validates user-grouped folds, takes whole training trips, removes the training user's contribution to their direct tourist count, and fits only trips that have a useful pair. It uses a fixed tree budget and exports the held-out scores without using those labels in prediction. [Training matrix](train_ranker.py#L229) · [Ranker fit](train_ranker.py#L260) · [Prediction writer](train_ranker.py#L300)
4. **Explain the serving flow.** The adapter loads the compatible model and Gold assets once. For each request it checks IDs, destination and bounds, deduplicates places, and derives taste from known past places outside the destination. For example, three park visits raise the history share for parks. Opportunity lift divides that share by the historical cities' average category supply plus `0.005`. The trained model produces the score. The explicitly preferred category tier and the canonical tie-break then determine the final order. With no usable history, it uses the fallback tuple. [Request adapter](serving.py#L215) · [Taste features](serving.py#L196)
5. **Explain the reason field.** When the category tier applies, the explanation says so. Otherwise the model can map a positive local feature contribution to a plain-language reason if the input supports it. The bias and per-feature contributions sum to the raw model score. A reason explains the implemented rule or model evidence. It does not establish what caused a person to like a place. [Explanation code](serving.py#L118)
6. **Close with measured evidence.** Show the stage comparison and the ablation. History added value within LambdaRank on this fold. The simpler Stage 1 score still won NDCG@10. Then show the catalog duplicate or the missing-score example to explain why software tests and ranking metrics answer different questions. [Benchmark](benchmark.py) · [Official evaluator](../evaluate.py)

### Live demonstration procedure

1. From the repository root, activate the Python 3.12 ML environment from the [ranking runbook](README.md). Use the Gold snapshot and saved popularity bundle below. The paths point to temporary audit assets. If they have been removed, rebuild the snapshot using the pinned release and train a new fold-0 bundle using the runbook.
2. For each profile, submit `tripworld_region_id="Q60"` and `dest_month=6`. Populate `visited_place_ids` with the listed IDs and `preferred_categories` with the listed exact schema values. Set `home_region_id="Q84"` for the three warm profiles. For cold start send an empty list with no category or home field.
3. Keep trip 2471 fixed for the first four examples. Compare the nature, culture and food lists. Remove `preferred_categories` from each request and compare again to isolate the explicit preference tier. The CLI outputs planner JSON.
4. For the damaged-input example use the altered scratch candidate file or reproduce the nulls and extra rows described above. Use the scoring harness to display the internal score or fallback tuple. A normal frontend client receives rank, metadata, and explanation.

```bash
RUN_ROOT=/tmp/tripworld-ranking-final.X2gubBAb
AUDIT_DIR=/tmp/tripworld-final-validation.eaDXrS4J
CANDIDATES="$RUN_ROOT/gold/candidates_popularity_top100_fold0.parquet"

python -m ml.ranking.serving \
  --gold-dir "$RUN_ROOT/gold" --model "$RUN_ROOT/popularity-fold0/ranker.joblib" \
  --candidates "$CANDIDATES" --trip-id 2471 --request "$AUDIT_DIR/nature.json"

PYTHONPATH="$PWD" python "$AUDIT_DIR/demo.py" "$RUN_ROOT" "$AUDIT_DIR"

python -m ml.ranking.benchmark \
  --gold-dir "$RUN_ROOT/gold" --run-dir "$RUN_ROOT/popularity-fold0"
```

### Questions your professor may ask

| Question | Answer to defend |
| --- | --- |
| Why LambdaRank instead of classification? | The task is ordering candidates within a trip. LambdaRank learns from relative relevance within each query and weights changes near the top. Its scores express ordering within a trip. |
| Why can a negative score appear first? | Scores are relative and uncalibrated. The higher raw score wins within a preference tier. A preferred category outranks other categories even when its raw score is lower. |
| What proves personalization? | The shared NYC pool controls candidate availability. The explicit categories changed the output, and the history-only rerun shows what the model does without that rule. On actual archived trips, removing history features reduced NDCG@10 by 0.01085 in this ablation. |
| How did you avoid leakage? | The evaluator holds out travelers, the trainer checks fold-specific stats, and each training user's own direct tourist counts are excluded from their inputs. A prospective claim also requires pre-request histories and out-of-fold upstream scores, which remain separate team work. |
| Why do all models have the same Recall@100? | All score the same pool of up to 100 candidates. Stage 2 changes which relevant places appear earlier. Improving the pool's recall belongs to retrieval. |
| How do you explain a result when history is missing? | The cold-start ordering uses training tourist visits, review counts, Stage 1 score, and the POI ID tie-break after preference and affinity checks. The API labels that path `stage2-fallback-v1`. |
| What would you ship to the planner today? | Start the controlled demo with Stage 1 ordering, then demonstrate the reranker as a separate option. The deployed route needs a real catalog and retrieval handoff, stricter readiness and entity cleanup, and stronger held-out evidence before making personalized quality claims. |
