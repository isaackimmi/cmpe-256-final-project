# Online inference architecture

`OnlineRecommender` loads a verified model bundle once and accepts independent planner requests. It returns a full, canonically hydrated candidate pool to share between recommendation browsing and feedback generation. The model code lives under `ml/` on `model_integration` at base `e137ff7621da3f8008305b20b7b497a4dd1cc907`. FastAPI and the frontend still use their existing routes. The startup factory is ready for the backend lifecycle integration after coordination. [Branch analysis](02_BRANCH_AND_PR_ANALYSIS.md) · [Adapter](../online.py) · [Original HTTP contract](../RANKING_INTEGRATION_CONTRACT.md#person-4-http-contract-today)

```mermaid
flowchart LR
    B[Verified bundle and canonical regions] --> L[Load once at startup]
    R[Destination and selected POI IDs] --> H[Validate IDs and resolve history]
    L --> H
    H --> S[Retrieve eligible destination Top 100]
    S --> M[Build trained feature matrix and score full pool]
    M --> P[Immutable candidates and raw scores]
    P --> F[Caller applies accepted feedback order]
    F --> V[Filter viewport and return up to ten]
```

## Startup and asset contract

Use `OnlineRecommender.from_bundle(run_dir, gold_dir, canonical_destinations, hybrid_manifest=None)` once per application process. The caller supplies the canonical ID set from the destination catalog. The adapter has no dependency on FastAPI, HTTP routes, or the Gemini provider. It loads POI and stats tables, the Stage 2 model, and the selected Stage 1 assets during initialization. Requests use in-memory state and read-only mapped vectors. [Factory](../online.py#L90)

| Asset | Required contract |
| --- | --- |
| Stage 2 `run_dir/manifest.json` and `ranker.joblib` | Use the current trainer's `--run-dir` export with `dataset_revision`. Verify the model SHA-256 before opening the trusted joblib. Match manifest metadata against the serialized model and use the existing LightGBM loader to verify feature names, order, and preprocessing. Require LambdaRank, current format, a valid fold, and a declared popularity or hybrid retrieval mode. |
| Gold POI data | `pois_clean.parquet` and `feat_poi_stats_foldN.parquet` must match the two hashes in the Stage 2 manifest, with `N` from the model's saved evaluation fold. Check string IDs, unique keys, expected numeric and boolean column types, and stats coverage for eligible places. `feat_user_locality_taste.parquet`, historical traveler IDs, and prediction exports are offline inputs. |
| Popularity Stage 1 | Reuse the batch membership, score formula and tie-break with the catalog and matching POI priors. The stats table stores `ln(1 + training_checkins)` and the adapter recovers the integer for the tie-break. Maintain a complete per-destination order so visited exclusions can be applied before the top-100 cutoff. |
| Hybrid Stage 1 | Supply a versioned JSON manifest with the actual checkpoint, normalized BGE `float32` matrix and ordered POI ID Parquet. Require the same dataset, fold, catalog/stats hashes, and candidate export SHA-256 used by Stage 2 fitting. Check declared region coverage against the canonical catalog, verify files and shapes, and strictly load the checkpoint. Build the exact city/item vectors from the checked assets at startup. The verified kernel uses exact inner products and RRF, so it needs no persisted FAISS index. |

The hybrid JSON uses the following format. Paths may be local paths relative to the manifest, and the listed destinations define full retrieval coverage. All hashes are required in a paired release. The stage-specific diagnostic may be loaded separately using the checked historical stats, as recorded in validation.

```json
{
  "format_version": 1,
  "algorithm": "two-tower-rrf-v1",
  "model_version": "release-version-from-asset-owner",
  "dataset_revision": "pinned-source-revision",
  "val_fold": 0,
  "poi_catalog_sha256": "verified-catalog-sha256",
  "poi_stats_sha256": "verified-fold-stats-sha256",
  "candidates_sha256": "verified-stage-1-training-export-sha256",
  "encoder_version": "pinned-encoder-version",
  "rrf": {"w_pop": 0.4, "w_sem": 0.05, "k_rrf": 40.0},
  "destinations": ["Q60"],
  "files": {
    "checkpoint": {"file": "two_tower_fold0.pt", "sha256": "verified-checkpoint-sha256"},
    "embeddings": {"file": "poi_embeddings.npy", "sha256": "verified-embeddings-sha256"},
    "embedding_ids": {"file": "poi_embedding_ids.parquet", "sha256": "verified-id-map-sha256"}
  }
}
```

The adapter reconstructs the checkpoint's 11 standardized item inputs and six query context values using the existing Two-Tower functions. The historical RRF version retains its original raw check-in tie-break for the popularity component. The separate popularity Stage 1 version uses the current fold-specific training count. A corrected RRF prior needs its own matching retrieval and ranking provenance. Torch loading uses the repo's trusted checkpoint path because the tracked file contains serialized NumPy metadata. Treat bundle files as immutable and provision them from a trusted release. [Hybrid implementation](../../retrieval/serving_hybrid.py) · [Provenance and historical priors](05_MODEL_ARTIFACT_INVENTORY.md#two-tower-input-and-provenance-checks)

## Request and scoring contract

```python
from ml.ranking.online import OnlineRecommender

engine = OnlineRecommender.from_bundle(run_dir, gold_dir, canonical_destination_ids)
request = {"tripworld_region_id": "Q60", "visited_place_ids": visited_place_ids}
base = engine.score(request)

# Feedback code can filter or reorder base IDs before calling select.
places_for_validation = [item.place for item in base.candidates]
visible = base.select(bounds, ordered_ids=accepted_ordered_ids)
```

- `score()` uses the usual `tripworld_region_id` or existing `destination_region_id` alias and accepts a collection of canonical POI IDs. It deduplicates selections, rejects malformed or unknown IDs, and distinguishes a known destination outside the bundle's coverage. Selected places outside the destination supply the profile. Unusable category/region metadata and noise entries contribute no taste features. All selected POIs are excluded from destination results before top-K selection.
- With no usable history, return real destination priors with `model_version="stage1-popularity-score"` and `raw_model_score=None`. This includes empty history and requests containing only unusable or destination-local history. Missing assets still fail initialization. One or two usable visits can be scored when model context is available. Quality for those cases has yet to be established by the historical minimum-three cohort.
- For warm hybrid retrieval, supply `dest_month` as the visitor's intended travel month and `home_region_id` as an explicit canonical home region. The audited checkpoint distinguishes home from prior-travel POIs by region and uses these categories and month in the query encoder. Missing warm hybrid context produces a clear request error. For popularity-backed ranking, the visitor can omit these inputs when the loaded LightGBM feature list excludes them. If the ranker uses a field, supply it explicitly. There is no inference from browser date or another traveler. [Feature coverage](07_ONLINE_FEATURE_COMPATIBILITY.md)
- Score the full eligible pool with `RecommendationRanker`'s history, taste, POI joins and imputation, followed by the artifact's exact `float32` feature order. Validate finite model scores and sort by descending score and ascending canonical POI ID. Each candidate carries its raw LightGBM score, Stage 1 score and rank, display fields, and a grounded explanation. These are ranking scores. Feedback-adjusted ordering lives with the caller.
- `ScoredPool.select(bounds, ordered_ids=...)` applies the caller's validated base-pool subset/order, then inclusive bounds, including antimeridian crossing, then the ten-result limit. It returns the established `{model_version, results}` shape with consecutive visible ranks and no internal score fields. `recommend(request)` is a convenience wrapper for unadjusted browsing. Malformed requests raise `ValueError`, a known unsupported destination raises `UnsupportedDestination`, and asset incompatibility raises `ArtifactError`. The backend can retain its existing 422 and 503 mappings when wiring the interface. [Output and selection](../online.py#L30)

## Runtime and changed files

The measured environment uses Python 3.12.3 with NumPy, pandas, PyArrow, DuckDB, joblib, scikit-learn and LightGBM from the ML environment. Hybrid adds CPU Torch. The encoder and standalone FAISS are used in offline asset preparation. Online inference has no dependency on training notebooks, plotting packages, external encoders, or subprocesses. Native wheels and deployed memory/latency still need to be verified on the serving image. [ML dependencies](../../requirements.txt) · [Neural dependencies](../../requirements-neural.txt) · [Measured environment](10_ONLINE_INFERENCE_VALIDATION.md)

| File | Change |
| --- | --- |
| `ml/ranking/online.py` | Strict bundle startup, request validation, full-pool orchestration, immutable scores and downstream projection. |
| `ml/ranking/serving.py` and `ml/ranking/features.py` | Reuse the existing eligibility, history, feature and hydration code while retaining the older CLI entry and fallback behavior. Share the existing hash operation. |
| `ml/retrieval/serving.py` and `ml/retrieval/baseline_popularity.py` | Load typed catalog/stats and reuse a single popularity formula across batch and serving. |
| `ml/retrieval/serving_hybrid.py` and `ml/retrieval/two_tower.py` | Validate the hybrid asset bundle and reuse item preprocessing, query math, exact retrieval and RRF. Keep plotting in the training path. |
| `ml/serving_assets.py` | Manifest, hash and feature snapshot validation. |
| `tests/test_online_inference.py` | Contract tests and opt-in real asset checks. |
| `ml/ranking/integration/09_ONLINE_INFERENCE_ARCHITECTURE.md` and `10_ONLINE_INFERENCE_VALIDATION.md` | Startup and request contracts, evidence and remaining release gates. |
