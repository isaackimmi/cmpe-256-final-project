# Long-tail personalized hybrid (v2), on top of PR #28

PR #28 connected the real Two-Tower + LightGBM pipeline to the app. Its audit
found that the model ignored traveler taste: 5 of 6 park-loving test travelers
got zero parks, and hybrid retrieval had dropped to 0.215 NDCG@10 because the
frozen Two-Tower checkpoint received redefined input features. This update
keeps PR #28's integration and replaces the models and data behind it. The goal
is personalized, long-tail recommendations, with NDCG@10 kept as a guardrail
(floor 0.25) rather than the target.

Model versions: ranker `lgbm_hybrid_longtail_v2`, retrieval
`hybrid-two-tower-rrf-local-v2`, serving popularity penalty β = 0.3.

## What changed

1. **Geo cleanup** (`ml/features/geo_cleanup.py`). POIs more than 300 km from
   their region's median location are marked non-recommendable; no rows, IDs or
   embedding order change. 2,052 POIs were flagged, 1,849 of them Malaysian or
   Singaporean venues tagged as Osaka (Q35765). The city-supply and user-taste
   tables are rebuilt on the cleaned catalog.
2. **Two-Tower retrained** on the current fold-safe POI statistics
   (`two_tower.py --gold-dir/--out-dir`). The architecture, Log-Q correction and
   training settings are unchanged; the best dev epoch was 7 of 12.
3. **Retrieval re-tuned for the long tail** (`ml/retrieval/rrf_sweep.py`). The
   RRF weights are w_pop 0.4, w_sem 0.25 (was 0.05), k 40. They were chosen on
   1,000 fold-0 trips from users outside the test sample: best tail Recall@100
   with overall Recall@100 within 0.02 of the best.
4. **Ranker trained for taste, not popularity** (`train_ranker.py`):
   - `--exclude-features log_train_tourist_visits city_pop_pct_rank log_n_checkins`
     removes the raw popularity counts.
   - `--tail-label-gain` grades positives so a long-tail hit is worth 3× a head
     hit (`ml/ranking/longtail.py`).
   - It trains on 123,692 trips / 12.3M rows; PR #28 used 6,939 trips.
   - Against a same-data baseline with all features, this ranker is more
     accurate (0.283 vs 0.272 NDCG@10) and more long-tail.
5. **Serving-time popularity penalty.** The final order is
   `z(score) − β·z(log1p(train visits))` within the request's candidate pool.
   β = 0.3 is read from `rerank.json` beside the ranker run, enforced in
   `ml/ranking/online.py`, and reported by `/ready`.
6. **Evaluation harness.**
   - `scripts/eval_personalization.py`: accuracy plus tail recall, tail share,
     novelty, personalization, coverage, taste match and junk share.
   - `scripts/eval_profiles.py`: the 24 synthetic traveler profiles.
   - `scripts/rerank_sweep.py`: the β sweep.

The head/tail split is computed per destination region from fold-safe visits.
HEAD is the smallest set of most-visited POIs that together hold at least 50% of
the region's visits; everything else is TAIL.

## Results

These use the same 2,000 fold-0 holdout trips as `HYBRID_LOCAL_REVIEW.md`, under
the team's retrospective preference-transfer evaluation.

| | Popularity | PR #28 | v2, no penalty | **v2 shipped (β 0.3)** |
|---|---|---|---|---|
| NDCG@10 | 0.2785 | 0.2675 | 0.2828 | 0.2630 |
| Recall@10 | 0.3528 | 0.3430 | 0.3601 | 0.3336 |
| Recall@100 (candidates) | 0.6805 | 0.6348 | 0.6710 | 0.6710 |
| Tail Recall@10 | 0.0174 | 0.0250 | 0.0384 | **0.0488** |
| Tail share of top 10 | 4.9% | 11.9% | 13.5% | **23.7%** |
| Personalization@10 (1 − Jaccard, same city) | 0.000 | 0.463 | 0.464 | **0.597** |
| Taste match@10 | 0.081 | 0.112 | 0.119 | **0.136** |
| Top-10 items in a history category | 52.4% | 63.7% | 66.7% | **72.7%** |
| Catalog coverage@10 | 0.0152 | 0.0199 | 0.0209 | **0.0237** |
| Junk share (no visits, <10 reviews) | 0.00% | 0.10% | 0.03% | 0.24% |

Paired bootstrap over trips (4,000 resamples, 95% CI):

| Comparison | Difference | 95% CI |
|---|---|---|
| Shipped vs PR #28, NDCG@10 | −0.0045 | [−0.0120, +0.0030] |
| Shipped vs PR #28, tail Recall@10 | +0.0238 | [+0.0146, +0.0332] |
| Shipped vs popularity, NDCG@10 | −0.0154 | [−0.0233, −0.0078] |
| v2 no-penalty vs popularity, NDCG@10 | +0.0043 | [−0.0022, +0.0106] |
| v2 no-penalty vs PR #28, NDCG@10 | +0.0152 | [+0.0087, +0.0218] |

What the numbers support:
- The shipped model's accuracy is indistinguishable from PR #28's, while its
  long-tail recall is about double.
- It scores 0.015 NDCG@10 below popularity in exchange for far more
  personalization; that trade is deliberate.
- Without the penalty, v2 matches popularity on accuracy but does not beat it.

Retrieval alone, on the same sample:

| | NDCG@10 | Recall@100 | Tail Recall@100 |
|---|---|---|---|
| Two-Tower, old checkpoint | 0.1628 | 0.6186 | 0.3386 |
| Two-Tower, retrained | 0.2553 | 0.6682 | 0.3777 |
| Hybrid, PR #28 | 0.2149 | 0.6348 | 0.3373 |
| Hybrid, v2 | 0.2621 | 0.6710 | 0.3794 |

### The audit's 24 traveler profiles, re-run

The audit's own scenario script was run unchanged against the v2 bundle. Each
cell counts matching-category places in the top 10, PR #28 → v2; the Mixed
column counts places matching any of the three categories.

| City | Culture | Outdoors | Nightlife | Mixed |
|---|---|---|---|---|
| New York | 1 → 10 | 0 → 9 | 3 → 2 | 2 → 6 |
| Tokyo | 3 → 4 | 0 → 3 | 0 → 0 | 1 → 0 |
| Kyoto/Osaka | 1 → 8 | 0 → 4 | 0 → 0 | 2 → 3 |
| Bangkok | 2 → 4 | 0 → 3 | 0 → 1 | 1 → 2 |
| Berlin | 1 → 7 | 0 → 3 | 5 → 4 | 1 → 3 |
| London | 1 → 7 | 1 → 5 | 0 → 1 | 2 → 6 |
| **Total** | **9 → 40** | **1 → 27** | **8 → 8** | **9 → 20** |

Other findings from the re-run:
- Outdoors profiles with zero parks: 5/6 → 0/6.
- London places shared by all four profiles: 9 → 2.
- Kyoto/Osaka results located in Malaysia or Singapore: 8 → 0.
- All of the audit's mechanical checks still pass: month and home changes,
  history order and duplicates, visited-place exclusion, 8 invalid inputs
  rejected, HTTP output equal to the direct model, cold-start popularity
  fallback.
- For the New York park lover, whose history is six parks in the UK, Germany
  and Thailand, PR #28 returned McSorley's Old Ale House, Olive Garden and
  Madison Square Garden. v2 returns Central Park, Brooklyn Bridge Park, The
  Battery, Madison Square Park, Union Square Park, Washington Square Park and
  the High Line.

### Serving parity

- On 40 random held-out trips, the live `OnlineRecommender` matches offline:
  identical candidate sets, raw scores within 1e-6, and identical β-reranked top
  10s.
- All 24 profile requests over HTTP equal the offline top 10s, at about 85 ms
  per request on one CPU thread.
- Python tests: 189 passed, 8 skipped.

## Choices and limitations

- **β choice.** The sweep's mechanical rule picked β = 0.4, ahead of 0.3 by
  0.0002 tail Recall@10, which is noise. β = 0.4's tune-half NDCG of 0.256 sits
  at the 0.25 floor, so 0.3 was used. That call was made after the report-half
  numbers had been seen, so the report half is not a fully blind check for β.
  The tune half shows the same pattern (`data/v2/eval/rerank_new_v2b.json`).
- **Nightlife did not improve** (8 → 8 matches). London nightlife still leads
  with Harrods and Selfridges.
- **Popular non-matches remain** in Tokyo outdoors (service areas, Makuhari
  Messe) and Bangkok outdoors (5 malls).
- **Home region matters less.** In the New York reference case, changing it
  changes scores but no longer the top 10.
- **Unreachable targets.** 1,979 trips, 3 of them in the sample, list visits at
  flagged POIs; their trips are themselves mislabeled. Training keeps those
  visits as unreachable targets via `--allow-unrecommendable-targets`, so they
  count as misses for every method.
- **Venue mismatches remain.** Google↔Foursquare mismatches (e.g. "Wynn Las
  Vegas") are not fixed; none appeared in the 24 profiles.
- **POI statistics not recomputed.** `feat_poi_stats_fold0` keeps its
  pre-cleanup values apart from the recommendable flag, because the Two-Tower
  checkpoint and serving manifest are pinned to it.
- **Unverified encoder.** The embeddings are the audit's L2-normalized copy of
  the existing BGE cache, and the original encoder run is unverified. The
  manifest records this.
- **Scope.** Retrospective evaluation only; no production or pre-trip claim. No
  deployment change.

## Reproduce

Start from a PR #28-compatible Gold directory (`$G0`; see `LOCAL_HYBRID.md`).
The run above used the audit's rebuild of it.

```sh
G0=data/gold; G=data/v2/gold_v2; REV=254f142dfef42104783754019f7b7f4cfbf8d9a8+gold_v2-geo300km
ENC=existing-local-cache-L2-normalized-for-audit-original-encoder-unverified
export OMP_NUM_THREADS=1   # required on macOS whenever torch and lightgbm share a process

# 1. Geo cleanup. Writes pois_clean and feat_poi_stats_fold0; link the other tables.
python -m ml.features.geo_cleanup --src $G0 --dst $G --max-km 300
for f in cv_folds trips_multicity trip_history_exploded trip_targets_exploded poi_embedding_ids; do
  ln -s "$(realpath $G0/$f.parquet)" $G/$f.parquet; done
ln -s "$(realpath $G0/poi_embeddings.npy)" $G/poi_embeddings.npy
python -m ml.features.build_locality_features --val-fold 0 --gold-dir $G --out-dir data/v2/feat_build
cp data/v2/feat_build/feat_city_supply.parquet data/v2/feat_build/feat_user_locality_taste.parquet $G/

# 2. Two-Tower (MPS or CUDA if available, about 7 minutes on an M-series Mac).
python -m ml.retrieval.two_tower --val-fold 0 --epochs 12 --gold-dir $G --out-dir data/v2/tt

# 3. RRF sweep. The test sample is the PR #28 run's stage1 trip IDs.
python -m ml.retrieval.rrf_sweep --mode sweep --gold-dir $G --checkpoint data/v2/tt/two_tower_fold0.pt \
  --sample data/v2/tt/sample_trip_ids.parquet --out-dir data/v2/tt/rrf_sweep

# 4. Candidates (about 21 minutes): exact test sample for fold 0, 35k trips per training fold.
python -m ml.retrieval.export_hybrid_bundle --gold-dir $G --checkpoint data/v2/tt/two_tower_fold0.pt \
  --output data/v2/serving_v2 --dataset-revision $REV --encoder-version $ENC --trips-per-fold 35000 \
  --include-trip-ids data/v2/tt/sample_trip_ids.parquet --w-pop 0.4 --w-sem 0.25 --k-rrf 40 \
  --model-version hybrid-two-tower-rrf-local-v2 --checkpoint-retrained

# 5. Ranker (about 2.5 minutes).
python -m ml.ranking.train_ranker --candidates $G/candidates_hybrid_top100_fold0.parquet --gold-dir $G \
  --val-fold 0 --threads 5 --memory-limit 6GB --train-sample-trips 140000 --allow-unrecommendable-targets \
  --dataset-revision $REV --name lgbm_hybrid_longtail_v2 --run-dir data/v2/runs/new_v2b \
  --tail-label-gain --exclude-features log_train_tourist_visits city_pop_pct_rank log_n_checkins

# 6. β sweep, then write rerank.json (popularity_penalty_beta 0.3, plus the formula
#    string from ml.ranking.online.POPULARITY_PENALTY_FORMULA).
python scripts/rerank_sweep.py --preds data/v2/runs/new_v2b/predictions.parquet --gold-dir $G \
  --sample-from data/v2/tt/sample_trip_ids.parquet --name new_v2b --ndcg-floor 0.25

# 7. Search catalog matching the cleaned POIs.
python -m backend.place_catalog build --source $G/pois_clean.parquet --output data/v2/serving_v2/places.sqlite
```

`data/v2/tt/sample_trip_ids.parquet` holds the 2,000 trip IDs from PR #28's
`hybrid-ranking-run/stage1.parquet`.

To evaluate, see the usage in each script's `--help`. The 24-profile check is
`scripts/eval_profiles.py --run-dir data/v2/runs/new_v2b --gold-dir $G
--hybrid-manifest data/v2/serving_v2/hybrid.manifest.json`.

## Serve

```sh
export TRIPWORLD_RANKER_RUN_DIR=$PWD/data/v2/runs/new_v2b TRIPWORLD_GOLD_DIR=$PWD/data/v2/gold_v2 \
  TRIPWORLD_HYBRID_MANIFEST=$PWD/data/v2/serving_v2/hybrid.manifest.json \
  TRIPWORLD_PLACES_DB=$PWD/data/v2/serving_v2/places.sqlite \
  ITINERARY_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m uvicorn backend.main:app --port 8130
```

`/ready` must report `lgbm_hybrid_longtail_v2` and `"popularity_penalty_beta": 0.3`.
A portable archive (`backend.package_hybrid_bundle --prefix
tripworld-hybrid-longtail-v2`) now includes `run/rerank.json`. Its hybrid
manifest must reference `../gold/`; package from a directory with that sibling
layout.
