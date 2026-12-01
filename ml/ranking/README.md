# Stage 2 personalized ranking

Stage 2 reorders the candidates supplied by Stage 1. The offline trainer fits LightGBM LambdaRank with one query per trip. The request adapter filters the candidate pool, applies the saved model or a deterministic fallback, and returns up to ten unique places for the planner. The current FastAPI planner route serves fixtures. The adapter is ready for the backend to call once canonical catalog IDs and request-time retrieval are available.

## Files

| File | Responsibility |
| --- | --- |
| `features.py` | Validates exported candidates and Gold schemas, defines the feature order, and builds training and inference matrices. |
| `train_ranker.py` | Audits an all-fold handoff, validates the selected holdout, fits the ranker, and streams predictions for that holdout. |
| `inference.py` | Validates a trusted model artifact and feature snapshot, scores offline candidate Parquet, and selects Top K per trip. |
| `serving.py` | Loads stable model and catalog assets once, prepares history and candidate features for a request, and returns planner JSON with explanations. |
| `benchmark.py` | Checks a run bundle and compares its Stage 1 and Stage 2 predictions with the official evaluator on the same Gold holdout. |
| `test_serving.py`, `test_benchmark.py` | Exercise the request and training contracts with controlled fixtures. |

See the [integration contract](RANKING_INTEGRATION_CONTRACT.md), [architecture](STAGE2_RANKING_ARCHITECTURE.md), and [finalization plan](FINALIZATION_PLAN.md).

## Offline inputs

Use a single TripWorld snapshot and the same outer holdout for retrieval, POI statistics, and ranking. The `fold` on a candidate row is the traveler's fold. The `foldN` suffix on the file represents the holdout excluded by the exporter. Candidate rows need a trip ID, POI ID, numeric Stage 1 score, rank, month, and past-city and past-POI counts. The trainer checks destination and row fold against Gold and rejects duplicate trip/POI keys. It expects eligible training and holdout groups. Hybrid retrieval can deliver fewer than 100 candidates for some destinations.

| File under `data/gold/` | Role |
| --- | --- |
| `candidates_popularity_top100_foldN.parquet` or `candidates_hybrid_top100_foldN.parquet` | All-fold Stage 1 candidates. An evaluation-only Stage 1 prediction file omits required training context. |
| `trips_multicity.parquet` and `cv_folds.parquet` | Gold trip context and shared user-grouped splits. |
| `trip_targets_exploded.parquet` | Unique observed destination POIs used to label training and evaluation candidates. |
| `pois_clean.parquet` | Canonical POI IDs, categories, destination, eligibility, and display metadata. |
| `feat_poi_stats_foldN.parquet` | Fold-specific POI popularity and rating statistics. |
| `feat_user_locality_taste.parquet` | Observed category affinity per `(trip_id, venue_schema)`. |

## Prepare the data

From the repository root with Python 3.12:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r ml/requirements.txt
```

Use the team's matching Gold and candidate snapshot when available. To regenerate the shared inputs locally, download the pinned raw TripWorld release and run the existing producers:

```bash
HF_HUB_DISABLE_XET=1 .venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id="CRUISEResearchGroup/TripWorld",
    repo_type="dataset",
    revision="254f142dfef42104783754019f7b7f4cfbf8d9a8",
    local_dir="data/tripworld",
    allow_patterns=[
        "pois.parquet", "metadata/metadata_all.parquet",
        "region_labels.parquet", "travel_behaviors.parquet",
    ],
)
PY
.venv/bin/python -m ml.data_pipeline
.venv/bin/python -m ml.features.build_locality_features --val-fold 0
.venv/bin/python -m ml.retrieval.baseline_popularity --val-fold 0 --top-k 100
```

For hybrid, use Person 2's matching `candidates_hybrid_top100_fold0.parquet` with the split and retrieval provenance. Rebuilding hybrid requires the BGE POI embeddings and row-ordered ID index, a compatible fold-0 Two-Tower checkpoint, and Gold history. The current Two-Tower loader expects the old shared `feat_poi_stats.parquet` path. Person 2 needs to use the fold-specific input and verify checkpoint compatibility before generating a fresh export. The hybrid popularity tie-break also needs the training-only count helper used by the popularity exporter. Run the hybrid exporter without `--val-only` once those assets and changes are ready. [Hybrid exporter](../retrieval/hybrid_retriever.py) · [Two-Tower loader](../retrieval/two_tower.py#L268)

## Audit, train, and compare

Choose a new run directory so the previous model and metrics can be reproduced.

```bash
GOLD_DIR=data/gold
CANDIDATES="$GOLD_DIR/candidates_popularity_top100_fold0.parquet"
RUN_DIR=/tmp/tripworld-popularity-fold0
REVISION=254f142dfef42104783754019f7b7f4cfbf8d9a8

.venv/bin/python -m ml.ranking.train_ranker \
    --gold-dir "$GOLD_DIR" --candidates "$CANDIDATES" --val-fold 0 \
    --threads 2 --memory-limit 2GB --audit-only

.venv/bin/python -m ml.ranking.train_ranker \
    --gold-dir "$GOLD_DIR" --candidates "$CANDIDATES" --val-fold 0 \
    --name lgbm_popularity_v2 --train-sample-trips 10000 \
    --threads 2 --memory-limit 2GB --dataset-revision "$REVISION" --run-dir "$RUN_DIR"

.venv/bin/python -m ml.ranking.benchmark --gold-dir "$GOLD_DIR" --run-dir "$RUN_DIR"
```

The audit prints the actual input schema, candidate coverage by fold, candidate count distribution, optional-signal missing counts, and holdout candidate recall. The run directory contains:

- `ranker.joblib` with the model, feature order, fit configuration, fold and source identity.
- `predictions.parquet` and `stage1.parquet` with identical holdout keys and `(trip_id, poi_id, score)` columns. The baseline uses the Stage 1 score as exported. Both files contain every scored candidate.
- `manifest.json` with input and output hashes, software versions, feature list and coverage. The directory is published after all files are ready.

The benchmark prints JSON with NDCG@10, Recall@10/20/100, MRR, hit rate, catalog coverage, and category diversity for both models, plus the NDCG@10 and Recall@10 deltas. It checks the evaluation Gold files against the manifest. The original CLI remains available without `--run-dir` and writes to `data/preds/` and `backend/artifacts/`. It supports evaluator-compatible output using `ml.evaluate --no-log`. The original checked-in 23-feature starter artifact must be retrained for the current feature schema.

To measure the effect of history on a popularity candidate pool, repeat the run with the same split, sample budget, and a different bundle path. Add:

```text
--exclude-features n_history_cities n_history_pois user_cat_visits user_prior_travel_cat_visits user_cat_share avg_hist_supply_share opportunity_lift user_cat_diversity
```

On hybrid, Stage 1 itself uses history. A downstream feature ablation only measures the effect of the features removed from Stage 2.

### Real fold-0 popularity benchmark

Both LambdaRank runs used the pinned release above and the current shared producers, with 10,000 sampled training trips. The trainer retained 8,915 trips with informative pairs and scored 8,880,988 candidates across all 89,201 holdout trips.

| Ranking on the same popularity candidates | NDCG@10 | Recall@10 | Recall@100 |
| --- | ---: | ---: | ---: |
| Stage 1 popularity score | 0.26980 | 0.35062 | 0.69000 |
| LambdaRank with history | 0.26860 | 0.35170 | 0.69000 |
| LambdaRank with the history features removed | 0.25775 | 0.33959 | 0.69000 |

History features improved NDCG@10 by 0.01085 within LambdaRank. The personalized run improved Recall@10 by 0.00108 and placed 0.00120 below Stage 1 on NDCG@10. Use the Stage 1 ordering for the default demo if NDCG@10 is the deciding metric, and keep the reranker available for comparison. These are retrospective results from one fold using the published history rules. A pre-trip evaluation and a real hybrid benchmark remain open.

## Model and personalization

- There are 17 active base features: Stage 1 score and rank, month and history counts, six POI signals, and six category-taste signals. Hybrid adds up to five. It exports `sem_sim_mean`, `sem_sim_max`, `sem_sim_top3`, and `two_tower_score`. Stage 2 can derive `sem_stage1a_score` as `0.5 * sem_sim_mean + 0.5 * sem_sim_top3`. The hybrid `stage1_score` itself is reciprocal rank fusion.
- The trained model uses observed destination POIs as binary positives. It samples whole training trips outside the holdout and fits only queries with both a positive and a negative candidate. The tree budget is fixed and the official holdout is used only for evaluation. The trainer checks saved log tourist counts against the training folds and removes each training traveler's own target visits from their direct tourist-count feature.
- In the planner adapter, known past visits are deduplicated and exclude noise and the requested destination from taste calculation. Category share and opportunity lift use the same Gold category vocabulary and city supply definition as training. The adapter keeps missing travel month and unknown home/travel status as missing model inputs where relevant. Explicit preferred categories, if provided, order matching candidates before other candidates. Within a preference group, the model score and then canonical POI ID determine the order.
- A cold start, a missing or incompatible artifact, missing matching model assets, or a mismatched retrieval mode uses `stage2-fallback-v1`. The fallback orders by explicit category match, history category share, training tourist count, review activity, and Stage 1 score when appropriate. A cold-start hybrid query uses catalog popularity evidence instead of personalized retrieval scores. Ties resolve by POI ID.
- Model explanations use positive local LightGBM feature contributions backed by the input values. A preferred category is explained explicitly. The fallback can describe a matching prior category. The API returns a neutral destination explanation when the available evidence supports no more specific reason.

## Offline and planner inference

Run offline inference on a known trip from the export, using the model and feature snapshot from the same bundle. Replace `TRIP_ID` with one value from the candidate file.

```bash
.venv/bin/python -m ml.ranking.inference \
    --gold-dir "$GOLD_DIR" --model "$RUN_DIR/ranker.joblib" \
    --candidates "$CANDIDATES" --trip-id "$TRIP_ID" --top-k 10
```

The offline CLI prints the trip, rank, POI ID, score, model version, and available display metadata. Its strict Parquet validation catches bad keys and data drift. The request adapter handles incomplete rows, excludes ineligible and previously visited places, enforces bounds including antimeridian bounds, and returns an empty result for an empty eligible pool.

For a planner smoke test, save this shape as `request.json` with canonical IDs from the snapshot. For an archived candidate file, use the trip's corresponding destination and history and select that single trip with `--trip-id`.

```json
{
  "tripworld_region_id": "Q42",
  "visited_place_ids": [],
  "preferred_categories": ["schema:ArtMuseum"],
  "dest_month": 5
}
```

```bash
.venv/bin/python -m ml.ranking.serving \
    --gold-dir "$GOLD_DIR" --model "$RUN_DIR/ranker.joblib" \
    --request request.json --candidates "$CANDIDATES" --trip-id "$TRIP_ID" \
    --retrieval-mode popularity
```

Use `--retrieval-mode hybrid` for request-scoped hybrid candidates. Use `--strategy stage1` to reproduce the Stage 1 ordering after eligibility checks. Without explicit category selections it orders by the exported score and then POI ID, as the evaluator does. The response version for popularity is `stage1-popularity-score`. The default strategy `auto` selects a compatible trained model when usable history is present, otherwise it uses the history and popularity fallback.

The JSON response has `model_version` and up to ten `results` with canonical `id`, name, region, coordinates, category, locality, rank, and explanation. Construct `RecommendationRanker.from_gold(gold_dir, model_path)` once in the backend startup lifecycle, then pass the request and its candidate DataFrame to `rank_request`. The catalog is required for all strategies. Startup diagnostics are available through `model_status`.

## Tests

```bash
.venv/bin/python -m pytest -q ml/ranking/test_serving.py ml/ranking/test_benchmark.py \
    tests/test_stage2_ranking.py tests/test_ml_spine.py
```

The suite checks a pool of 100, partial and empty pools, deduplication, invalid inputs, destination and bounds, saved-model inference and explanations, preference changes, fallback, user-isolated counts, snapshot drift, and official comparison. Three spine checks require a generated `data/gold/` snapshot when run with default paths. Fixture outcomes establish software behavior.

The implementation was also exercised against the real fold-0 snapshot. A 100-candidate request reloaded the saved model and returned the same ten POIs in order as offline inference. The cold-start request returned ten places with the fallback version. An isolated HTTP smoke test used the planner request and result schemas with the proposed string model-version field. Loading the full catalog and model took 0.68 seconds on the test machine. Twenty warm 100-candidate calls averaged 73 milliseconds for request ranking, excluding retrieval and HTTP.

## Remaining team handoffs

- **Person 1.** Agree on prediction time and provide point-in-time histories and priors. Published Gold allows some history visits at or after destination start. User-disjoint folds and excluding a training user's direct target counts do not establish prospective validity.
- **Person 2.** Supply fold-matched Stage 1 bundles, remove the hybrid path and raw popularity issues, and produce user-out-of-fold scores and priors for stacked training. The ranker can validate values, counts and hashes. It cannot recover timestamps or training membership from a score column.
- **Backend and Person 4.** Resolve search, visit and result IDs to the same TripWorld catalog, call request-time Stage 1 and the ranking adapter, and allow real model versions in the backend response schema. Review empty histories and the optional date/category fields before exposing them. The frontend response type already permits a string model version.
