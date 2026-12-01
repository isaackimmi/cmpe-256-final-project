# Stage 2 ranking integration contract

The producer and HTTP contracts describe the team code at `6c07294`. The Stage 2 request adapter below is implemented on top of that checkout. The offline and request tests use the exporter schema. The real hybrid export and its matching inputs still need a team handoff. [Ranking runbook](README.md) · [Pre-implementation audit](CURRENT_STATE_ANALYSIS.md) · [Finalization plan](FINALIZATION_PLAN.md)

## Person 2 to Person 3 offline handoff

Use `data/gold/candidates_hybrid_top100_foldN.parquet` for hybrid ranking or `data/gold/candidates_popularity_top100_foldN.parquet` for the simpler baseline. Both producers emit one row per destination-local recommendable POI per trip. The pool can contain fewer than 100 rows. `trip_id` is unique across the Gold snapshot, so the ranker enforces one `(trip_id, poi_id)` row and one consistent context per trip. The filename's `foldN` is the outer holdout used to build retrieval features. Each record's `fold` is its own user's fold. The hybrid exporter writes the all-fold candidate file only when run without `--val-only`. The file under `data/preds/` has a scoring interface and cannot supply missing training or request context. [Hybrid export](../retrieval/hybrid_retriever.py#L243), [popularity export](../retrieval/baseline_popularity.py#L69), [candidate audit](features.py#L131)

| Field | Producer meaning and format | Stage 2 checks and use |
| --- | --- | --- |
| `trip_id` | Gold integer trip key, written as `BIGINT` equivalent | Required. Must fit in `BIGINT`. Determines the query group and joins Gold. |
| `poi_id` | Gold POI key, a string in the Foursquare namespace | Required. Nonblank, unique per trip and present as recommendable in the catalog. |
| `fold` | Integer user fold, 0–4 | Required for training and compared against the canonical trip and shared CV mapping. Optional for inference. |
| `user_id` | Gold traveler key, integer | Populated by both exporters. If present, must be non-null and consistent per trip. Training compares it with the canonical trip. It never enters the feature matrix. |
| `dest_region_id` | Destination string. TripWorld regions use Wikidata IDs. | Both exporters supply it. If present, Stage 2 checks consistency per trip. Training always checks the candidate POI's region against the Gold trip. Inference checks the region only when this field is present. |
| `dest_month` | Integer month from the earliest destination check-in in the Gold record | Required in `1..12`. Included as a numeric feature. |
| `n_history_cities`, `n_history_pois` | Integer counts from canonical deduplicated trip history | Required and nonnegative in the ranker. Training checks exact agreement with Gold. The benchmark eligibility rules are stricter than inference. |
| `stage1_rank` | One-based integer retrieval rank | Required, `>=1`. A numeric feature and a stable input sort key. |
| `stage1_score` | Numeric retrieval score, higher for stronger retrieval evidence | Required and finite after the model's float cast. Hybrid uses reciprocal rank fusion. Popularity uses weighted tourist-count, review-count, and rating terms. Compare runs with the same score semantics. |
| `sem_sim_mean` | Hybrid dot product between a candidate embedding and the normalized pooled history embedding. The name refers to pooling. | Numeric and optional. This differs from taking the arithmetic mean of individual cosine similarities. |
| `sem_sim_max`, `sem_sim_top3` | Best single-history match and mean of up to the best three per-POI similarities | Numeric and optional. `sem_sim_top3` must not exceed `sem_sim_max` beyond float tolerance. The hybrid computes both on the final candidate pool. |
| `sem_stage1a_score` | `0.5 * sem_sim_mean + 0.5 * sem_sim_top3` | Stage 2 derives it if both components are available and checks the value if supplied with both. The hybrid export omits this column and uses pooled-history similarity for the semantic RRF branch. |
| `two_tower_score` | Learned destination-local score from the checkpoint, including its POI bias | Numeric and optional, with finite values when supplied. |

Optional numerical nulls and NaNs remain missing in new model inputs. Semantic values, including a supplied blend, are bounded to `±1.001` to allow numeric tolerance. Zero is passed to the model as a value. Hybrid currently emits zeros for several empty-embedding cases, so a consumer cannot always tell a genuine zero from missing evidence. `stage1_rank` is positive but the current validator does not enforce gap-free ranks or the requested Top K. The popularity export's candidate-rank tie-breakers and numeric evaluator `score` are distinct. Use the exported numeric score and the evaluator's POI-ID tie-break when constructing a Stage 1 score baseline. [Feature expressions](features.py#L117), [hybrid scoring](../retrieval/hybrid_retriever.py#L102), [popularity scoring](../retrieval/baseline_popularity.py#L38)

### Required data and joins

| Input under `data/gold/` | Keys and use | Producer |
| --- | --- | --- |
| `trips_multicity.parquet` | One row per `trip_id` with `user_id`, `fold`, `dest_region_id`, month, history counts, and `n_target_pois`. Includes historical and target POI lists for upstream use. The ranker validates candidate context against this table during training. | Shared spine |
| `cv_folds.parquet` | One `fold` per `user_id`. Benchmarks use the same user split. | Shared spine |
| `trip_targets_exploded.parquet` | Unique target rows per trip and POI, tagged with `fold`. The label join uses `(trip_id, fold, poi_id)` and takes presence as binary relevance. | Shared spine |
| `trip_history_exploded.parquet` | Deduplicated trip/POI history with `source_region_id`, `venue_schema`, `is_home`, user and fold. Used upstream to derive taste and Two-Tower features. | Shared spine |
| `pois_clean.parquet` | One row per `poi_id`. Requires `region_id`, `venue_schema`, and `is_recommendable` for ranking, with optional `name` in inference. Gold also supplies `lat`, `lon`, `city_name`, and category/rating metadata for serving use. | Shared spine |
| `feat_poi_stats_foldN.parquet` | One row per `poi_id`. Joins onto candidates and must match the outer fold selected for training or saved in the model for inference. Training verifies `train_tourist_visits` against the excluded-fold target counts for rows present. | Person 1 |
| `feat_user_locality_taste.parquet` | One row per `(trip_id, venue_schema)` for previously visited categories, with history counts, shares, opportunity lift and diversity. Stage 2 left-joins candidate category and fills missing values with defaults. | Person 1 |
| `poi_embeddings.npy` and `poi_embedding_ids.parquet` | BGE embedding matrix and its row-ordered POI ID index, used by the hybrid exporter and its separate Two-Tower checkpoint. | Person 2 |

Training requires the candidate file, the catalog and both feature tables, trips, target rows, and CV assignments. Inference requires the candidate file, a compatible model, the catalog, the model-fold POI table, and the taste table. The six features removed by recent ablations still exist in the upstream schema checks. Retain the existing upstream columns or agree on a new schema version. The hybrid producer is currently blocked on clean data layouts because its shared workspace opens `feat_poi_stats.parquet`. A compatible schema alone cannot establish that a received export used the correct Gold inputs and model. Ask for a matching data bundle and provenance. [Gold builder](../data_pipeline.py), [locality builder](../features/build_locality_features.py), [Stage 2 feature sources](features.py#L62), [hybrid workspace](../retrieval/two_tower.py#L268)

### How history becomes ranking features

Offline user history is a deduplicated list of POIs and source regions for a Gold trip. Person 2 computes semantic and learned retrieval scores from the history. Person 1 computes per-category affinity and historical city supply. Stage 2 receives the two history counts in the candidate file and looks up the matching category row. Neither the ranker nor its CLI computes taste features from a list of place IDs. A new trip ID with no matching taste row can mathematically receive defaults, but that does not recreate personalized training features. The current pipeline has no explicit preference, free-text, or user feedback input beyond historical check-ins. [User encoder inputs](../retrieval/two_tower.py#L404), [taste features](../features/build_locality_features.py#L149), [feature assembly](features.py#L229)

## Person 3 outputs

| Consumer | What exists now |
| --- | --- |
| Official evaluator | `data/preds/{name}_foldN.parquet` has exactly `(trip_id BIGINT, poi_id string, score DOUBLE)`, one row per validation candidate. It includes all scored candidates, so the official evaluator can compute its own Top 10, 20, and 100. The evaluator resolves ties by POI ID ascending. |
| Offline inference | `rank_candidates()` returns `trip_id`, `rank`, `poi_id`, `score`, `model_version`, `name`, `venue_schema`, and `dest_region_id`, ordered per trip. Default `top_k=10`; the CLI selects one trip. It returns fewer than ten for a small nonempty pool and errors for an empty selected candidate set. It supports larger pools through `--top-k`. |
| Model handoff | The trainer supports the original `backend/artifacts/{name}_foldN.joblib` output. The preferred `--run-dir` produces `ranker.joblib`, `predictions.parquet`, `stage1.parquet`, and `manifest.json` together. Both variants include the model, ordered feature schema, settings, and fold. The bundle adds input/output hashes and environment versions. The committed starter artifact predates this format and fails current validation. |

[Output writer](train_ranker.py#L258) · [Inference](inference.py#L75) · [Evaluator](../evaluate.py#L29)

Training, inference, and the ranking benchmark accept `--gold-dir`. The benchmark verifies the manifest against that snapshot and calls the shared evaluator for Stage 1 and Stage 2 on the same holdout.

## Person 4 HTTP contract today

`GET /api/destinations/search` and `GET /api/places/search` proxy to FastAPI. The searches support `q`, `limit` from 1 to 100, and `offset` from zero, returning `{items, next_offset}`. The current list uses fixture IDs such as `demo-kyoto` and `a1-mamas`. `POST /api/recommendations` forwards to `POST /recommendations`. [Search schema](../../backend/schemas/search.py), [Next.js recommendation route](../../frontend/app/api/recommendations/route.ts), [fixture catalog](../../backend/catalog.py)

```json
{
  "tripworld_region_id": "demo-kyoto",
  "visited_place_ids": ["a1-mamas", "a1-golf"],
  "bounds": {"west": 135.73, "south": 34.98, "east": 135.82, "north": 35.05}
}
```

The history list must contain at least one known place ID. Bounds are optional, inclusive, and permit longitude ranges crossing the antimeridian. FastAPI also accepts `destination_region_id` as a request alias. The request has no trip ID, user ID, destination month, prior-visit timestamps, or explicit preference fields. Response `model_version` is currently the literal `stub-v1` in FastAPI, while the frontend type is a string. `results` has at most ten ordered entries with `id`, `name`, `tripworld_region_id`, `lat`, `lng`, optional nullable `locality` and `category`, and required `rank` and `explanation`. The model's raw `score` is absent from the HTTP contract. An empty valid viewport returns `results: []`. Unknown IDs and invalid bounds return `422`. [FastAPI request and response models](../../backend/schemas/recommendations.py), [place model](../../backend/models.py), [frontend types](../../frontend/lib/types.ts), [fixture route](../../backend/routes/recommendations.py)

## Proposed planner handoff for team review

The implemented `RecommendationRanker.from_gold(gold_dir, model_path)` loads matching catalog and feature assets once at startup. Call `rank_request(request, candidates, retrieval_mode="popularity")` using canonical IDs and the trusted Stage 1 rows for this request. Provide `retrieval_mode="hybrid"` for the hybrid export and `strategy="stage1"` to use the supplied Stage 1 scores. Column `poi_id` is required. The adapter reads `stage1_rank`, `stage1_score`, and optional hybrid columns when present. Candidate rows' region is confirmed against the catalog. Extra columns such as training labels are ignored.

The adapter accepts the current request shape with canonical identifiers. It also accepts an empty history and optional `dest_month`, `home_region_id`, and `preferred_categories` values for future callers. Preferred categories are exact Gold `venue_schema` strings. Known, distinct non-noise past places outside the destination supply category affinity. Missing month and unknown home/travel status remain missing where they affect model inputs. The result shape matches the frontend's type and carries the actual model version or `stage2-fallback-v1`.

The backend and retrieval owners still need to connect the adapter to a live request. Keep the existing response shape, and resolve the following details with the team. [Request adapter](serving.py)

| Decision | Suggested first implementation | Owner to confirm |
| --- | --- | --- |
| Canonical IDs and demo | Use canonical Gold `poi_id` and `region_id` consistently across search, request, recommendations, and pins. Update the sample-trip seed when the UI uses a real catalog, or keep the sample flow as an explicit fixture mode. | Backend/catalog owner and Person 4 |
| Request context and history | Agree on the destination-month source and allowed history shape. Resolve and deduplicate visited IDs, derive the count and category features with the same definitions used in training, and document whether a simple location list can approximate the Gold home/other-city distinction. Agree on empty, sparse, unknown, and unusable histories. The current public request has no field that can reconstruct this distinction. | Person 1, Person 2, backend, and Person 4 |
| Live Stage 1 and bounds | Expose a request-scoped destination retriever. Preserve destination, visited-place exclusion, and viewport semantics. Filter eligible visited/viewport candidates before taking the final Top 10 and agree whether bounded requests retrieve fresh in-bounds candidates or filter a predefined pool. With a predefined pool, measure in-bounds coverage and handle empty windows explicitly. | Person 2, backend, and Person 4 |
| Stage 2 output mapping | Join ranking output to canonical catalog data. Map `poi_id` to `id`, `dest_region_id` to `tripworld_region_id`, and `lon` to `lng`. Preserve score ordering, return consecutive ranks, and supply factual explanations with display-ready category/locality. Update the backend's model-version schema to convey the actual ranker or the chosen fallback. | Person 3, backend, and Person 4 |
| Fallback and performance | Use an explicitly identified destination-popularity fallback for sparse history or unavailable model/feature assets if the team chooses that behavior. Reuse loaded assets and measure the whole request, especially repeated map requests against the proxy's ten-second timeout. Keep scores internal to the first frontend integration. | Person 2, Person 3, and backend |
| Optional itinerary pool | Build a separately agreed 15–20 item list enriched with coordinates, ratings, and faithful attribution. The current offline helper can select a larger pool, while the PRD describes additional data and grounding rules beyond that selection. | Person 3 and the Stage 3 owner |

[Current planner behavior](../../frontend/app/page.tsx) · [Stage 3 PRD](../../docs/PRD_stage3_ai_agent.md)
