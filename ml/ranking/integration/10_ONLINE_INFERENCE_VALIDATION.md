# Online inference validation

The adapter scored two different visitor histories with a real-data LightGBM diagnostic model and the verified popularity retriever. It also loaded the tracked Two-Tower checkpoint and regenerated embeddings and used them for actual hybrid Stage 1 requests. A matched production hybrid LightGBM bundle remains unavailable, so the production pair has no end-to-end verification. [Artifact inventory](05_MODEL_ARTIFACT_INVENTORY.md) · [Startup and serving contract](09_ONLINE_INFERENCE_ARCHITECTURE.md)

## Real popularity and LightGBM requests

The compatible Stage 2 diagnostic `lgbm_planner_popularity_diagnostic_v1` is under `/tmp/tripworld-online-inference.hOR3Jg/popularity-run`. It was fit once offline with the existing trainer on 5,000 sampled real fitting trips from the current fold-0 popularity handoff. The trainer retained 4,446 informative groups and 442,359 fitting rows. The 15-feature model excludes `dest_month` and `user_prior_travel_cat_visits` so the submitted POI IDs suffice for both profiles. The manifest pins the raw dataset, catalog, fold-0 stats and candidate export. [Training code](../train_ranker.py#L348)

Both requests targeted New York `Q60` using canonical London catalog IDs. The histories were composed for the demonstration. The POIs, features, retrieval priors and learned weights are real. Neither request supplied archived traveler, trip, or taste-table data.

| Visitor selections | Canonical visited POI IDs |
| --- | --- |
| Gunnersbury Park, Kensington Gardens, St James's Park | `foursquare:4d52bfb4e02754813108b8b6`, `foursquare:4b7ffcd1f964a520e94830e3`, `foursquare:4ac518cdf964a520f2a520e3` |
| Victoria and Albert Museum, The British Museum, The National Gallery | `foursquare:4ae2d9f8f964a5208d8f21e3`, `foursquare:4ac518d2f964a5203da720e3`, `foursquare:4ac518cdf964a520e6a520e3` |

| Rank | Parks history | Raw score | Culture history | Raw score |
| ---: | --- | ---: | --- | ---: |
| 1 | Central Park | 0.74668 | The Metropolitan Museum of Art | 1.25416 |
| 2 | The Metropolitan Museum of Art | 0.39177 | Times Square | 0.07033 |
| 3 | Times Square | 0.07033 | Central Park | -0.19418 |
| 4 | Apple Fifth Avenue | -1.19817 | The Museum of Modern Art | -1.13585 |
| 5 | Washington Square Park | -1.23885 | Apple Fifth Avenue | -1.19817 |

Both requests scored the same 100 eligible candidates with the same model, and the returned top tens differed. The automated check verified finite scores, repeated scoring with reordered history, and Stage 1 membership and scores against the actual fold-0 popularity export. The empty-history call also returned 100 real candidates, labeled `stage1-popularity-score` with no raw LightGBM score. The elapsed initialization was about 5.8 seconds locally. The first parks request took 0.26 seconds, the culture request took 0.11 seconds, and cold-start scoring took 0.03 seconds. These observations exclude the HTTP application and provider. [Real pipeline test](../../../tests/test_online_inference.py)

Re-running the refactored batch popularity producer on the real fold-0 data reproduced all 8,880,988 candidate keys, scores and ranks exactly against the prior export. The comparison joined on `(trip_id, poi_id)`. [Shared popularity query](../../retrieval/baseline_popularity.py)

The official evaluator compared the diagnostic ranker on the same 89,201 retrospective fold-0 trips and candidate keys. The diagnostic demonstrates model execution and personalization. Its NDCG@10 was lower than Stage 1, and the prior prediction-time history findings still apply.

| Same-pool benchmark | NDCG@10 | Recall@10 | Recall@100 | Hit Rate@10 | MRR@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Popularity Stage 1 | 0.26980 | 0.35062 | 0.69000 | 0.58875 | 0.33193 |
| Diagnostic LambdaRank | 0.26476 | 0.35064 | 0.69000 | 0.59109 | 0.32346 |

[Same-pool benchmark](../benchmark.py) · [Prior prediction-time findings](06_MODEL_EVALUATION_REPORT.md#leakage-checks)

## Real hybrid Stage 1

Loaded the tracked `backend/artifacts/two_tower_fold0.pt` on CPU under the version `two-tower-fold0-historical-rrf-diagnostic`. The diagnostic manifest is `/tmp/tripworld-online-inference.hOR3Jg/hybrid-diagnostic.json`. It links the historical rebuilt fold stats and the scoped BGE asset set from the model-readiness audit. The ID-aligned matrix contains 31,467 embeddings, and the four complete candidate regions contain 24,761 destination POIs. The actual Stage 1 test used New York `Q60` for both profiles, with the same history selections as above and explicit `dest_month=6` and `home_region_id="Q84"`. Both produced 100 unique, destination-local candidates with finite signals and different top tens. An exclusion probe marked the highest-ranked place visited and verified a refill to 100. [Scoped asset construction](06_MODEL_EVALUATION_REPORT.md#four-destination-stage-1-replay) · [Retriever validation](../../retrieval/serving_hybrid.py)

For the prior audited cohort of 383 archived requests, the request retriever was fed the same verified history POI IDs, month and home region as each offline reference. It matched all 100 candidate IDs on every request and reproduced the complete order on 382 of 383. The largest absolute RRF difference for a common ID was about `0.000017317`. This compares CPU request scoring to the batch path using the reconstructed assets. The adapter receives only POI history and the explicit context in these requests. The archived keys identify the reference rows for comparison. Replay output is in `/tmp/tripworld-online-inference.hOR3Jg/hybrid-parity.log`.

The standalone hybrid check uses the historical feature regime verified in the prior audit. A separate unit test exercises paired hybrid Stage 1 and Stage 2 orchestration with synthetic release files. It verifies validation and wiring, and supplies no production calibration or quality evidence. [Historical artifact compatibility](05_MODEL_ARTIFACT_INVENTORY.md#two-tower-input-and-provenance-checks)

## Commands and test results

Python 3.12.3, NumPy 2.5.5, pandas 3.1.2, PyArrow 26.0.1, DuckDB 2.0.1, joblib 1.6.0, scikit-learn 1.9.1 and LightGBM 4.7.0 were used. The hybrid checks also used Torch 2.15.0+cpu. The neural runtime loaded prebuilt BGE vectors. [Prior environment and raw revision](06_MODEL_EVALUATION_REPORT.md#reproduction)

The offline diagnostic fit and benchmark can be replayed with a fresh run directory using the real current Gold snapshot from the prior audit.

```bash
READINESS=/tmp/tripworld-model-readiness.ee6EXg
AUDIT=/tmp/tripworld-online-inference.hOR3Jg
ML_PY=/tmp/tripworld-audit.7ES3SW/python/bin/python
GOLD="$READINESS/current/data/gold"

"$ML_PY" -m ml.ranking.train_ranker --gold-dir "$GOLD" \
  --candidates "$GOLD/candidates_popularity_top100_fold0.parquet" \
  --val-fold 0 --threads 4 --memory-limit 2GB --train-sample-trips 5000 \
  --exclude-features dest_month user_prior_travel_cat_visits \
  --dataset-revision 254f142dfef42104783754019f7b7f4cfbf8d9a8 \
  --name lgbm_planner_popularity_diagnostic_v1 --run-dir "$AUDIT/popularity-rerun"
"$ML_PY" -m ml.ranking.benchmark --gold-dir "$GOLD" --run-dir "$AUDIT/popularity-run"
```

Executed the complete Python suite in an isolated copy of the repository with the rebuilt Gold directory at `data/gold`. The following command includes the opt-in real tests. Without the test asset variables, those tests skip explicitly. The historical hybrid manifest follows the schema in the architecture report and references the audited historical stats and regional vectors.

```bash
export PYTHONPATH="$READINESS/neural-env/lib/python3.12/site-packages"
export TRIPWORLD_TEST_GOLD="$GOLD"
export TRIPWORLD_TEST_RANKER="$AUDIT/popularity-run"
export TRIPWORLD_TEST_HISTORICAL_GOLD="$READINESS/historical/data/gold"
export TRIPWORLD_TEST_HYBRID_MANIFEST="$AUDIT/hybrid-diagnostic.json"
cd "$AUDIT/validation"
PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 \
  "$ML_PY" -m pytest -q -r a -p no:cacheprovider tests ml/ranking
```

The suite reported **139 passed, 15 passing subtests, and zero skips**. It covers the original contracts, strict missing/incompatible asset failures, real legacy checkpoint rejection, feature order and dtype, selected-place personalization, empty and sparse history, destination isolation, visited exclusions and refill, deterministic ties, nonfinite scoring failure, immutable request state, concurrent requests, and antimeridian and downstream filtering. [Test suite](../../../tests/test_online_inference.py)

| Verified file | SHA-256 |
| --- | --- |
| Diagnostic `popularity-run/ranker.joblib` | `00b5a1fdb8c685c9b61fde8ca9a8d2e22456b5fb332483de5a90f4b1dd04c553` |
| Diagnostic `popularity-run/manifest.json` | `7d1ebab468ef5c8f8ba6e2316b8413bef83c11ebb9726ca8ac9b4e2e6ce43c88` |
| `backend/artifacts/two_tower_fold0.pt` | `8dfd8141345f0b3d109eaa779735d3bcb5acf12ffa9a262c516a42c5638e038d` |
| Historical scoped `regional/gold/poi_embeddings.npy` | `ece2ea8ddc89d0d77f7b0540a2b06ded32197f8e5f83462c7a2e81e7554c87be` |
| Historical scoped `regional/gold/poi_embedding_ids.parquet` | `7cb5f59709edcaa5c5078327b4c6c1003f0636fc911f6830228c8a6f421c7c08` |

Production rollout still needs the matched hybrid release, a planner input policy or a validated unknown-context model, prediction-time quality evidence, and coordinated application wiring. The tracked legacy LightGBM remains incompatible with the current loader. The diagnostic checkpoint and results are isolated from the repository and deployment. [Readiness decision](08_MODEL_READINESS_REPORT.md)
