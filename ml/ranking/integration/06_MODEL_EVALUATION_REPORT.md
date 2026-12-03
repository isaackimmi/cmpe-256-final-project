# Model evaluation report

The full popularity benchmark reproduced. Frozen Two-Tower and hybrid retrieval beat popularity on both NDCG@10 and Recall@100 in a fixed four-destination replay of 383 real trips. There is no newly reproduced Stage 2 result. The tracked LightGBM artifact fails current validation, and newer rankers and their prediction files were unavailable. Retrospective feature timing also prevents using these results as estimates of pre-trip performance. [Artifact inventory](05_MODEL_ARTIFACT_INVENTORY.md) · [Deployment readiness](08_MODEL_READINESS_REPORT.md)

## Evaluation method

- Use TripWorld revision `254f142dfef42104783754019f7b7f4cfbf8d9a8`, with raw hashes checked against the versioned place manifest. All fresh quality measurements here use real data and the shared user-grouped fold 0. Each query is one retained Gold trip, and its relevant items are its distinct eligible destination targets. [Dataset snapshot](https://huggingface.co/datasets/CRUISEResearchGroup/TripWorld/tree/254f142dfef42104783754019f7b7f4cfbf8d9a8) · [Pin and hashes](../../../backend/artifacts/places.manifest.json)
- Use `ml.evaluate.evaluate_predictions`, with duplicate `(trip_id, poi_id)` predictions reduced by maximum score and ties resolved by POI ID. Uncovered trips remain in the denominator. Use the exported `score` for popularity. Its `stage1_rank`, used to construct the candidate pool, can use different tie criteria. Precision@10 supplements the official evaluator by averaging `hits in first ten ÷ 10` across the same trips, including zero for missing slots. Catalog coverage@10 is the distinct top-ten POI count divided by eligible POIs in evaluated regions. [Official evaluator](../../evaluate.py#L29) · [Popularity membership and score](../../retrieval/baseline_popularity.py#L37)
- Compare retrieval methods on the same queries, relevance labels, destination eligibility sets and 100-candidate budget. Each method selects its own candidates. A Stage 2 gain requires Stage 1 and Stage 2 scores on identical candidate keys, with the same fold and feature bundle. Current Stage 2 validation succeeded on the real hybrid candidate matrix. No ranking model was fit or scored in this phase. [Same-pool benchmark](../benchmark.py#L17)

## Full fold-0 popularity baseline

| Reproduced on 89,201 trips | Recall@100 | NDCG@10 | Recall@10 | Precision@10 | Hit Rate@10 | MRR@10 | Catalog coverage@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current Stage 1 popularity | **0.69000** | **0.26980** | **0.35062** | **0.08853** | **0.58875** | **0.33193** | **0.02228** |

All 89,201 trips received at least ten candidates. 86,471 received 100, and 77,692 had at least one relevant candidate in the top 100. The pool contains 8,880,988 fold-0 rows, between 51 and 100 candidates per trip, with median 100 and mean 99.56. The all-fold data audit found 44,286,839 rows and validated the full popularity export. The older leaderboard's popularity Recall@100 is `0.69014` under the prior producer. The reproduced number above uses the current training-user tie-break. [Leaderboard](../../../reports/leaderboard.csv) · [Candidate audit](../train_ranker.py#L110)

## Four-destination Stage 1 replay

Select up to 128 real fold-0 trips per region using `ORDER BY HASH(trip_id, 42), trip_id` in DuckDB `2.0.1`. The four regions were New York `Q60` (104 trips), London `Q84` (128), Boston `Q100` (23), and Osaka/Keihanshin `Q35765` (128). The audit verified the cohort trip rows, targets, and eligible destination POI memberships against the historical source export and the current Gold data. Historical neural assets included all 24,761 eligible destination POIs, plus all distinct POIs from cohort histories. The repository encoder regenerated 31,467 aligned `float32` embeddings in 202.3 seconds on CPU. No query substituted an unrelated history. This fixed sample covers those four regions and has a different region mix from all of fold 0. [Encoder](../../retrieval/semantic_retriever.py#L42) · [Artifact provenance](05_MODEL_ARTIFACT_INVENTORY.md#two-tower-input-and-provenance-checks)

| Reproduced on the same 383 trips | Recall@100 | NDCG@10 | Recall@10 | Precision@10 | Hit Rate@10 | MRR@10 | Catalog coverage@10 | Trips with a relevant candidate at 100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current Stage 1 popularity | 0.45000 | 0.17699 | 0.19607 | 0.08642 | 0.45953 | 0.26253 | 0.00162 | 280 |
| Standalone BGE semantic / FAISS | 0.07410 | 0.00505 | 0.00854 | 0.00209 | 0.02089 | 0.00612 | 0.04935 | 76 |
| Frozen Two-Tower, exact inner product | **0.49083** | 0.19549 | **0.22403** | **0.09765** | 0.51175 | 0.28163 | 0.00464 | **302** |
| Frozen hybrid RRF | 0.48978 | **0.19669** | 0.22204 | 0.09739 | **0.51697** | **0.28665** | 0.00384 | 301 |

Every method returned 100 unique candidates for each of the 383 trips. Two-Tower improved over popularity by `+0.04083` Recall@100 and `+0.01850` NDCG@10. Hybrid improved by `+0.03978` Recall@100 and `+0.01970` NDCG@10. The two neural configurations trade small changes at the different cutoffs on this slice. Hybrid uses the checkpoint, historical popularity prior, and BGE semantic ranking with the repository defaults `w_pop=0.40`, `w_sem=0.05`, `k_rrf=40`. It includes the old raw check-in tie-break. These neural results measure the historical feature regime with a recorded encoder pin, and the original encoder snapshot is unverified. [Standalone semantic retrieval](../../retrieval/semantic_retriever.py#L130) · [Exact retrieval](../../retrieval/two_tower.py#L649) · [RRF](../../retrieval/hybrid_retriever.py#L102)

The regional hybrid Parquet passed current inference-input checks against the rebuilt catalog, feature and taste tables. All 38,300 rows assembled into the expected 22-column `float32` matrix with no missing hybrid scores in this cohort. `train_ranker --audit-only` stopped at `No training candidates` because the export contains fold 0 only. This is a real data handoff test. It yields no Stage 2 scores and says nothing about the missing-signal distribution in all regions. [Input checks](../features.py#L137) · [Training fold requirement](../train_ranker.py#L181)

## Stage 2 evidence and limits

| Reported result on real data | NDCG@10 | Recall@10 | Recall@100 | Evidence status |
| --- | ---: | ---: | ---: | --- |
| Legacy `lgbm_locality_v1` | 0.28460 | 0.36681 | 0.69014 | Historical leaderboard. Current loader rejects the saved file. |
| Prior Stage 1 popularity, matched compared pool | 0.26980 | 0.35062 | 0.69000 | Reported same-pool comparison from the prior validation. Current Stage 1 scores independently reproduced above. |
| Prior `lgbm_popularity_v2`, with history | 0.26860 | 0.35170 | 0.69000 | Prior report. The bundle and saved predictions were unavailable. |
| Prior `lgbm_popularity_v2` history-feature ablation | 0.25775 | 0.33959 | 0.69000 | Prior same-pool report with history features removed. |
| Prior Stage 1 hybrid RRF | 0.28147 | 0.36335 | 0.70755 | Historical full-fold leaderboard. The 383-trip replay has its own results. |
| Prior hybrid LightGBM smoke fit | 0.29372 | — | 0.70755 | PR #5 report. No trained file and paired predictions to reproduce or validate. |

[Tracked leaderboard](../../../reports/leaderboard.csv) · [Prior same-pool Stage 2 comparison](../FINAL_VALIDATION_REPORT.md#real-fold-0-metrics) · [PR #5 historical smoke](https://github.com/isaackimmi/cmpe-256-final-project/pull/5)

The prior current-format popularity ranker gained `0.00108` Recall@10 and lost `0.00120` NDCG@10 against its Stage 1 pool. History improved NDCG@10 over the same ranker with history removed by `0.01085`. The latest deployable Stage 2 gain remains unverified. Precision and other metrics absent from a historical report were left unreported. The legacy file's internal training metric uses its own candidate-conditioned calculation and is excluded from official metrics.

The measurements above use no mock data, service fixtures, or synthetic rankers. The repository's fixture-based training and scoring tests establish software behavior and are separate from these results. The direct taste test used real histories and no LightGBM prediction. No successful online model request was executed. [Fixture-test scope](../README.md#tests) · [Feature parity](07_ONLINE_FEATURE_COMPATIBILITY.md#coverage-and-changes-required)

## Leakage checks

| Check | Evidence and consequence |
| --- | --- |
| User and key isolation | Verified zero multi-fold users, zero fold mismatches against `cv_folds`, zero held-out users also in fitting folds, zero within-trip history/target POI overlap, and zero ineligible or cross-region targets. These checks do not enforce timestamps. |
| Current item priors | Recomputed fold-0-excluded `train_tourist_visits` from target rows and verified all 687,173 POI statistics. Recomputed training-user check-in and user logs from deduplicated raw events. No count or log mismatch exceeded the audit tolerance. Those aggregates use off-fold users across recorded time. Before claiming prospective results, establish cutoff-aware aggregate and external rating/review snapshot policy. [Count builder](../../features/popularity.py#L10) |
| Precomputed taste joins | Verified unique `(trip_id, venue_schema)` keys and that saved visit and prior-travel counts agree with exploded history. In a separate 256-trip feature replay, the same observed history and historical home region produced 2,994 matching category rows in the serving taste computation. With home region omitted, all 2,994 observed-category prior-travel counts became missing. The join is isolated by historical trip. Its timing depends on the underlying history. [Taste builder](../../features/build_locality_features.py#L149) · [Online taste](../serving.py#L196) |
| Prediction-time history | Re-executed the repository EDA timing cells on the real raw files. 413,803 target-eligible records include an at-or-after-start home visit and 235,627 include one from an earlier-starting destination record. The groups overlap. A strict cutoff reduces all supported trips from 444,818 to 330,982. In fold 0 specifically, 82,936 of 89,201 trips lose at least one unique history POI, 1,521,072 trip–POI pairs become unavailable, and 22,742 drop below the three-POI minimum. The simulated decision time is immediately before the first observed destination visit. This materially changes the cohort and features. [History timing analysis](../../../notebooks/tripworld_eda.ipynb) · [Gold history rules](../../data_pipeline.py#L347) |
| Legacy popularity and model selection | The historical Two-Tower POI stats and hybrid tie-break used raw catalog counts with no fold filter on those inputs. The current stats change log check-ins, users and popularity percentiles. The historical LightGBM source also performed early stopping on its reported validation fold. Separate model selection from the final holdout and use approved time- and fold-safe priors for a new bundle. [Legacy window ordering](https://github.com/isaackimmi/cmpe-256-final-project/blob/ace2f57badb4089b3c884ccbd1cd65d04403227e/ml/features/build_locality_features.py) · [Legacy LightGBM training](https://github.com/isaackimmi/cmpe-256-final-project/blob/b456ad62ae0ebf279005c2506c4f479763302174/ml/ranking/train_ranker.py) |
| Stacked supervised features | The current hybrid generator reuses one outer-fold checkpoint to score all row folds. Fitting-side users can therefore have in-sample retrieval features. Current Stage 2 subtracts the fitting user's direct target count for `log_train_tourist_visits`; that does not undo upstream retrieval training or every derived prior. Cross-fit retrieval and affected priors by training user, and keep the outer evaluation fold untouched through model selection. [Hybrid loop](../../retrieval/hybrid_retriever.py#L243) · [Ranker training correction](../train_ranker.py#L229) |

## Reproduction

The isolated inputs and outputs are under `/tmp/tripworld-model-readiness.ee6EXg`. The current snapshot reuses checksum-verified real data from `/tmp/tripworld-audit.7ES3SW/source`. Base evaluation ran under Python `3.12.3`, DuckDB `2.0.1`, LightGBM `4.7.0`, PyArrow `26.0.1`, pandas `3.1.2`, and NumPy `2.5.5`. The separate neural CPU environment used Torch `2.15.0+cpu`, Sentence Transformers `6.3.0`, Transformers `5.25.1`, FAISS CPU `1.16.0`, and safetensors `0.8.0`. The commands below replay the checks using the generated files. [Full data preparation](../README.md#prepare-the-data) · [Artifact checksums](05_MODEL_ARTIFACT_INVENTORY.md#datasets-exports-and-mappings)

```bash
AUDIT=/tmp/tripworld-model-readiness.ee6EXg
ML_PY=/tmp/tripworld-audit.7ES3SW/python/bin/python
NEURAL_PY="$AUDIT/neural-env/bin/python"
cd "$AUDIT/current"
"$ML_PY" -m ml.evaluate --preds data/preds/baseline_popularity_fold0.parquet \
  --name readiness_popularity --fold 0 --no-log
"$ML_PY" -m ml.ranking.train_ranker --audit-only --val-fold 0 --threads 3 \
  --memory-limit 2GB --candidates data/gold/candidates_popularity_top100_fold0.parquet
PYTHONPATH="$PWD" "$ML_PY" "$AUDIT/diagnostics/eval_metrics.py" data/gold \
  data/preds/baseline_popularity_fold0.parquet
PYTHONPATH="$PWD" "$ML_PY" "$AUDIT/diagnostics/eval_metrics.py" "$AUDIT/regional/gold" \
  "$AUDIT/regional/preds/popularity_scope_fold0.parquet" \
  "$AUDIT/regional/preds/semantic_faiss_fold0.parquet" \
  "$AUDIT/regional/preds/two_tower_scope_fold0.parquet" \
  "$AUDIT/regional/preds/hybrid_stage1_fold0.parquet"
PYTHONPATH="$PWD" "$ML_PY" "$AUDIT/diagnostics/data_checks.py"
PYTHONPATH="$PWD" "$ML_PY" "$AUDIT/diagnostics/chronology.py"
PYTHONPATH="$PWD" "$ML_PY" "$AUDIT/diagnostics/taste_parity.py"
```

To rebuild, archive the current commit and `ace2f57badb4089b3c884ccbd1cd65d04403227e` into fresh `$AUDIT/current` and `$AUDIT/historical` directories. Stage the same four pinned raw inputs at `data/tripworld` in both. In both copies run `python -m ml.data_pipeline` and `python -m ml.features.build_locality_features --val-fold 0`. In `current` run `python -m ml.retrieval.baseline_popularity --val-fold 0 --top-k 100`. Save the encoder checkpoint at `$AUDIT/encoder` using the pinned BGE revision in the inventory. From `$AUDIT/historical`, run the scoped replay below with a fresh `$AUDIT/regional` output directory. The historical builder creates its own `feat_poi_stats.parquet`. The code uses that reconstructed artifact directly and leaves current fold-qualified stats separate.

```bash
HF_HUB_DISABLE_XET=1 "$ML_PY" - "$AUDIT" <<'PY'
from pathlib import Path
import sys
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id="BAAI/bge-small-en-v1.5",
    revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
    local_dir=Path(sys.argv[1]) / "encoder",
    allow_patterns=[
        "1_Pooling/config.json", "config.json", "config_sentence_transformers.json",
        "modules.json", "model.safetensors", "sentence_bert_config.json",
        "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt",
    ],
)
PY
cd "$AUDIT/historical"
PYTHONPATH="$PWD" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  OMP_NUM_THREADS=6 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=6 \
  "$NEURAL_PY" "$AUDIT/diagnostics/regional_replay.py" "$AUDIT"
```

Real regional audit file hashes appear below. Refresh the file hashes in a new run if its Parquet writer or hardware differs. Verify logical keys, feature values and prediction parity alongside byte identity.

| Regional file | SHA-256 from the executed replay |
| --- | --- |
| `gold/trips_multicity.parquet` | `cc2bb8564c0d6fd723f10dab6d6ae78d72c6eb10b0363935d4de6a0ce99d39ab` |
| `gold/poi_embeddings.npy` | `ece2ea8ddc89d0d77f7b0540a2b06ded32197f8e5f83462c7a2e81e7554c87be` |
| `gold/poi_embedding_ids.parquet` | `7cb5f59709edcaa5c5078327b4c6c1003f0636fc911f6830228c8a6f421c7c08` |
| `gold/candidates_hybrid_top100_fold0.parquet` | `19d48fc5b603750127420787b8b92bf96413157a06f75c7392e357c80c90c8cf` |

### Replay helpers for a fresh scratch directory

Save each helper in `$AUDIT/diagnostics` under the indicated filename. `regional_replay.py` expects `$AUDIT/current`, `$AUDIT/historical` and the pinned `$AUDIT/encoder` snapshot. Run the replay from the historical source directory and the metric and data checks from the current source directory, as shown above.

<details>
<summary>regional_replay.py</summary>

Stage 1 replay on the fixed real cohort.

```python
"""Replay existing Stage 1 routines on a fixed, actual fold-0 cohort."""
from pathlib import Path
import sys
import duckdb
import numpy as np
import pandas as pd
import torch
from ml.retrieval import semantic_retriever as semantic
from ml.retrieval import two_tower as tower
from ml.retrieval import hybrid_retriever as hybrid

audit_root=Path(sys.argv[1]).resolve()
historical=Path.cwd()
current=audit_root/"current"/"data"/"gold"
regional=audit_root/"regional"
gold=regional/"gold"
preds=regional/"preds"
gold.mkdir(parents=True)
preds.mkdir()
old_gold=historical/"data"/"gold"
checkpoint_path=historical/"backend"/"artifacts"/"two_tower_fold0.pt"
cities="'Q60','Q84','Q100','Q35765'"
with duckdb.connect(config={"threads":4}) as con:
    con.execute(f"CREATE VIEW old_pois AS SELECT * FROM '{old_gold}/pois_clean.parquet'")
    con.execute(f"CREATE VIEW old_trips AS SELECT * FROM '{old_gold}/trips_multicity.parquet'")
    con.execute(f"CREATE VIEW old_targets AS SELECT * FROM '{old_gold}/trip_targets_exploded.parquet'")
    con.execute(f"CREATE VIEW new_pois AS SELECT * FROM '{current}/pois_clean.parquet'")
    con.execute(f"CREATE VIEW new_trips AS SELECT * FROM '{current}/trips_multicity.parquet'")
    con.execute(f"CREATE VIEW new_targets AS SELECT * FROM '{current}/trip_targets_exploded.parquet'")
    con.execute(f"""
        CREATE TEMP TABLE cohort AS
        SELECT * FROM new_trips WHERE fold=0 AND dest_region_id IN ({cities})
        QUALIFY row_number() over(partition by dest_region_id ORDER BY hash(trip_id,42),trip_id)<=128
    """)
    assert not con.execute("SELECT * FROM cohort EXCEPT SELECT * FROM old_trips LIMIT 1").fetchall()
    for source,target in (("old_targets","new_targets"),("new_targets","old_targets")):
        assert not con.execute(f"SELECT * FROM {source} SEMI JOIN cohort USING(trip_id) EXCEPT SELECT * FROM {target} LIMIT 1").fetchall()
    for source,target in (("old_pois","new_pois"),("new_pois","old_pois")):
        assert not con.execute(f"""
            SELECT poi_id,region_id FROM {source} WHERE is_recommendable AND region_id IN ({cities})
            EXCEPT
            SELECT poi_id,region_id FROM {target} WHERE is_recommendable AND region_id IN ({cities})
            LIMIT 1
        """).fetchall()
    print("city, evaluation trips and eligible destination POIs",con.execute(f"""
        SELECT C.dest_region_id, C.trips, P.n FROM (
          SELECT dest_region_id,count(*) trips FROM cohort GROUP BY 1
        ) C JOIN (
          SELECT region_id,count(*) n FROM old_pois WHERE is_recommendable GROUP BY 1
        ) P ON C.dest_region_id=P.region_id ORDER BY 1
    """).fetchall())
    con.execute(f"COPY (SELECT * FROM cohort ORDER BY trip_id) TO '{gold}/trips_multicity.parquet' (FORMAT parquet)")
    con.execute(f"""
        COPY (
          SELECT DISTINCT P.* FROM old_pois P SEMI JOIN (
            SELECT poi_id FROM old_pois WHERE is_recommendable AND region_id IN ({cities})
            UNION SELECT unnest(history_pois) AS poi_id FROM cohort
          ) ids USING(poi_id)
          ORDER BY P.poi_id
        ) TO '{gold}/pois_clean.parquet' (FORMAT parquet)
    """)
    con.execute(f"""
        COPY (SELECT h.* FROM read_parquet('{old_gold}/trip_history_exploded.parquet') h
              SEMI JOIN cohort c USING(trip_id) ORDER BY trip_id,poi_id)
        TO '{gold}/trip_history_exploded.parquet' (FORMAT parquet)
    """)
    con.execute(f"""
        COPY (SELECT p.* FROM read_parquet('{audit_root}/current/data/preds/baseline_popularity_fold0.parquet') p
              SEMI JOIN cohort c USING(trip_id))
        TO '{preds}/popularity_scope_fold0.parquet' (FORMAT parquet)
    """)
for name in ("feat_poi_stats.parquet","trip_targets_exploded.parquet"):
    (gold/name).symlink_to(old_gold/name)
for module in (semantic,tower,hybrid):
    module.DATA_GOLD_DIR=gold
    module.PREDS_DIR=preds
hybrid.ARTIFACTS_DIR=checkpoint_path.parent
torch.set_num_threads(6)
torch.set_num_interop_threads(2)
print("encoding frozen BGE on all eligible candidate POIs plus cohort history",flush=True)
poi, emb = semantic.encode_pois(model_name=str(audit_root/"encoder"), batch_size=256, use_fp16=False)
ids = pd.read_parquet(gold/"poi_embedding_ids.parquet")["poi_id"]
assert ids.is_unique and ids.tolist()==poi["poi_id"].tolist()
assert emb.shape==(len(ids),384) and np.isfinite(emb).all()
norms=np.linalg.norm(emb,axis=1)
print("embedding alignment",emb.shape,emb.dtype,len(ids),float(norms.min()),float(norms.max()),flush=True)
assert float(np.max(np.abs(norms-1)))<1e-4
print("running standalone semantic retriever",flush=True)
semantic.run_semantic_retrieval(val_fold=0,top_k=100)
print("running frozen Two-Tower exact MIPS retriever",flush=True)
ckpt = torch.load(checkpoint_path,map_location="cpu",weights_only=False)
assert ckpt["val_fold"]==0
ws=tower.load_poi_workspace(0,schema_vocab=ckpt["schema_vocab"],num_mean=ckpt["num_mean"],num_std=ckpt["num_std"])
model=tower.LocalityTwoTower(**ckpt["config"]).eval()
model.load_state_dict(ckpt["state_dict"],strict=True)
trips = pd.read_parquet(gold/"trips_multicity.parquet")
ctx = tower.compute_trip_user_features(trips,ws)
tower.retrieve_top_k_batched_faiss(model,ws,trips,*ctx,"cpu",top_k=100).to_parquet(preds/"two_tower_scope_fold0.parquet",index=False)
print("running hybrid fusion on the same fold-0 slice",flush=True)
hybrid.run_hybrid_retrieval(val_fold=0,top_k=100,val_only=False)
print("only fold 0 exists in this scoped candidate Parquet",flush=True)
```

</details>

<details>
<summary>eval_metrics.py</summary>

Official metrics with candidate coverage and Precision@10.

```python
"""Compute audit coverage/Precision@10 on precisely the official score order."""
import json
import sys
from pathlib import Path
import duckdb
from ml import evaluate

gold = Path(sys.argv[1]).resolve()
evaluate.DATA_GOLD_DIR = gold
for argument in sys.argv[2:]:
    pred = Path(argument).resolve()
    official = evaluate.evaluate_predictions(pred, fold=0)
    with duckdb.connect(config={"threads": 3}) as con:
        con.execute("CREATE TEMP TABLE eval AS SELECT trip_id FROM read_parquet(?) WHERE fold = 0", [str(gold / "trips_multicity.parquet")])
        con.execute("""
            CREATE TEMP TABLE top100 AS
            SELECT p.trip_id, p.poi_id,
                   row_number() over(partition by p.trip_id order by p.score DESC, p.poi_id ASC) AS rank
            FROM (
              SELECT preds.trip_id, preds.poi_id, max(preds.score) AS score
              FROM read_parquet(?) preds JOIN eval USING(trip_id)
              GROUP BY preds.trip_id,preds.poi_id
            ) p QUALIFY rank <= 100
        """, [str(pred)])
        candidates = con.execute("""
            WITH hits AS (
              SELECT p.trip_id,count(*) AS n,
                     count(*) FILTER (WHERE t.poi_id IS NOT NULL AND p.rank<=10) AS h10,
                     count(t.poi_id) AS h100
              FROM top100 p LEFT JOIN read_parquet(?) t
                   ON p.trip_id=t.trip_id AND p.poi_id=t.poi_id
              GROUP BY p.trip_id
            )
            SELECT count(*) AS trips, count(n) AS with_candidates,
                   count(n) FILTER (WHERE n>=10) AS with_10,
                   count(n) FILTER (WHERE n=100) AS with_100,
                   count(n) FILTER (WHERE h100>0) AS with_relevant_at_100,
                   sum(n)::BIGINT AS candidate_rows_at_100,
                   min(coalesce(n,0)) AS min_candidates,
                   median(coalesce(n,0)) AS median_candidates,
                   avg(coalesce(n,0)) AS mean_candidates,
                   avg(coalesce(h10,0)/10.0) AS precision_10
            FROM eval LEFT JOIN hits USING(trip_id)
        """,[str(gold / "trip_targets_exploded.parquet")])
        extra = dict(zip([item[0] for item in candidates.description], candidates.fetchone()))
    print(json.dumps({"file": pred.name, **official, **extra}, indent=2))
```

</details>

<details>
<summary>data_checks.py</summary>

Fold, count and taste-join checks.

```python
import duckdb
from ml.features.popularity import create_training_poi_counts

with duckdb.connect(config={"threads":3, "memory_limit":"3GB"}) as c:
    for name,file in {
        "trips":"trips_multicity","cv":"cv_folds","h":"trip_history_exploded","y":"trip_targets_exploded",
        "p":"pois_clean","ps":"feat_poi_stats_fold0","taste":"feat_user_locality_taste"
    }.items():
        c.execute(f"CREATE VIEW {name} AS SELECT * FROM 'data/gold/{file}.parquet'")
    create_training_poi_counts(c,0)
    queries={
        "users with multiple trip folds":"SELECT count(*) FROM (SELECT user_id FROM trips GROUP BY user_id HAVING count(DISTINCT fold)>1)",
        "trip mismatches against canonical fold map":"SELECT count(*) FROM trips LEFT JOIN cv USING(user_id) WHERE trips.fold IS DISTINCT FROM cv.fold",
        "held-out users also in training":"SELECT count(*) FROM (SELECT user_id FROM trips WHERE fold=0 INTERSECT SELECT user_id FROM trips WHERE fold<>0)",
        "history-target POI overlaps within trips":"SELECT count(*) FROM h JOIN y USING(trip_id,poi_id)",
        "ineligible targets or cross-region targets":"SELECT count(*) FROM y LEFT JOIN p USING(poi_id) WHERE p.is_recommendable IS DISTINCT FROM true OR p.region_id IS DISTINCT FROM y.dest_region_id",
        "stats rows, active POI stats not found, bad tourist count, bad training checkin logs and user logs":"""
            WITH visits AS (SELECT poi_id,count(*) n FROM y WHERE fold<>0 GROUP BY poi_id)
            SELECT count(ps.poi_id),count(*) FILTER (WHERE ps.poi_id IS NULL),
               count(*) FILTER (WHERE ps.train_tourist_visits IS DISTINCT FROM coalesce(visits.n,0)),
               count(*) FILTER (WHERE abs(ps.log_n_checkins - ln(1.0+coalesce(tc.checkins,0))) > 1e-9),
               count(*) FILTER (WHERE abs(ps.log_n_users - ln(1.0+coalesce(tc.users,0))) > 1e-9),
               count(*) FILTER (WHERE ps.log_n_checkins IS NULL OR ps.log_n_users IS NULL)
            FROM p LEFT JOIN ps USING(poi_id) LEFT JOIN visits USING(poi_id) LEFT JOIN training_poi_counts tc USING(poi_id)
        """,
        "duplicate or null taste keys":"SELECT count(*) FROM (SELECT trip_id,venue_schema FROM taste GROUP BY ALL HAVING count(*)>1 OR trip_id IS NULL OR venue_schema IS NULL)",
        "taste rows that cannot be derived from Gold history counts":"""
            WITH counts AS (
                SELECT trip_id,venue_schema,count(*) n,count(*) FILTER (WHERE NOT is_home) n_travel
                FROM h GROUP BY ALL
            )
            SELECT count(*) FROM taste t LEFT JOIN counts c USING(trip_id,venue_schema)
            WHERE t.user_cat_visits IS DISTINCT FROM c.n OR t.user_prior_travel_cat_visits IS DISTINCT FROM c.n_travel
        """,
        "fold0 history rows, nonsearchable POI rows, affected trips and home-region label discrepancies":"""
            SELECT count(*),
                count(*) FILTER (WHERE p.is_recommendable IS DISTINCT FROM true),
                count(distinct h.trip_id) FILTER (WHERE p.is_recommendable IS DISTINCT FROM true),
                count(*) FILTER (WHERE h.is_home IS DISTINCT FROM (h.source_region_id=t.home_region_id))
            FROM h LEFT JOIN p USING(poi_id) JOIN trips t USING(trip_id)
            WHERE t.fold=0
        """,
        "distinct fold-0 target POIs with positive raw catalog check-in totals":"""
            SELECT count(DISTINCT y.poi_id)
            FROM y JOIN p USING(poi_id)
            WHERE y.fold=0 AND p.n_checkins>0
        """,
        "fold0 historical travel-home classification coverage":"""
            SELECT count(DISTINCT trip_id), count(DISTINCT trip_id) FILTER (WHERE NOT is_home)
            FROM h WHERE fold=0
        """
    }
    for key,query in queries.items():
        print(key,c.execute(query).fetchone(),flush=True)
```

</details>

<details>
<summary>chronology.py</summary>

Notebook timing replay and the fold-0 aggregate.

```python
"""Replay the two source-audit notebook cells and aggregate retained fold-0 history loss."""
import json
from pathlib import Path
import duckdb

with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as con:
    con.execute("CREATE VIEW pois AS SELECT * FROM 'data/tripworld/pois.parquet'")
    con.execute("CREATE VIEW meta AS SELECT * FROM 'data/tripworld/metadata/metadata_all.parquet'")
    con.execute("CREATE VIEW travel AS SELECT * FROM 'data/tripworld/travel_behaviors.parquet'")
    cells = json.loads(Path("notebooks/tripworld_eda.ipynb").read_text())["cells"]
    g = {"con": con, "display": lambda _data: None}
    for idx in (18, 19):
        exec("".join(cells[idx]["source"]),g)
    for key in ("timing_issues","tied_start_summary","timing_retention_summary"):
        print(key,g[key].to_json(orient="records"))
    summary = con.execute("""
        SELECT count(*) AS fold0_trips,
               count(*) FILTER (WHERE history_before IS DISTINCT FROM t.n_history_pois) AS different_history_counts,
               count(*) FILTER (WHERE history_before > history_after) AS trips_losing_usable_pois,
               sum(history_before-history_after)::BIGINT AS lost_unique_trip_poi_pairs,
               count(*) FILTER (WHERE history_after < 3) AS would_fail_min_history,
               min(history_after) AS min_strict_pois
        FROM read_parquet('data/gold/trips_multicity.parquet') t
        LEFT JOIN timing_trips src ON src.user_id=t.user_id AND src.trip_seq=t.trip_seq
           AND src.dest_start=t.dest_start_ts AND src.r_o=t.dest_region_id
        LEFT JOIN timing_retention h ON src.audit_trip_id=h.audit_trip_id AND t.user_id=h.user_id
        WHERE t.fold=0
    """)
    print("fold0",dict(zip([d[0] for d in summary.description],summary.fetchone())))
```

</details>

<details>
<summary>taste_parity.py</summary>

Archived-input parity for request-time taste code.

```python
"""Replay the current taste function with the same archived history, without model scoring."""
from ml.ranking.serving import RecommendationRanker
from ml.ranking.features import TASTE_DEFAULTS
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

gold=Path("data/gold")
ranker=RecommendationRanker.from_gold(gold)
with duckdb.connect(config={"threads": 3}) as c:
    c.execute("""
        CREATE TEMP TABLE chosen AS SELECT trip_id, dest_region_id, home_region_id, history_pois,
            n_history_cities, n_history_pois FROM 'data/gold/trips_multicity.parquet'
            WHERE fold=0 ORDER BY hash(trip_id,42),trip_id LIMIT 256
    """)
    trips=c.table("chosen").df()
    taste=c.execute("""
        SELECT t.* FROM 'data/gold/feat_user_locality_taste.parquet' t
        SEMI JOIN chosen c USING(trip_id)
    """).df().set_index(["trip_id","venue_schema"])
    differs={}
    missing_context_rows=0
    checked_rows=0
    filtered_history_rows=0
    for trip in trips.itertuples(index=False):
        idx=ranker._catalog.index.intersection(trip.history_pois)
        history=ranker._catalog.loc[idx]
        history=history[(history["region_id"]!=trip.dest_region_id)&~history["is_noise"]]
        assert len(history)==trip.n_history_pois and history["region_id"].nunique()==trip.n_history_cities
        filtered_history_rows+=int((~history["is_recommendable"]).sum())
        observed=ranker._taste(history,trip.home_region_id).sort_index()
        actual_fields=list(TASTE_DEFAULTS)
        expected=taste.loc[trip.trip_id].sort_index() if trip.trip_id in taste.index else observed.iloc[:0]
        assert observed.index.tolist()==expected.index.tolist()
        assert np.allclose(observed[actual_fields].astype(float),expected[actual_fields].astype(float),atol=1e-7,rtol=0)
        checked_rows+=len(observed)
        unknown=ranker._taste(history,None)
        assert unknown["user_prior_travel_cat_visits"].isna().all()
        missing_context_rows+=len(unknown)
    print("archived feature parity trips, category rows, prior counts missing with no home, history rows unavailable in UI search sample",
          len(trips),checked_rows,missing_context_rows,filtered_history_rows)
```

</details>

<details>
<summary>normalization_probe.py</summary>

Compare saved Two-Tower normalization with the two stats snapshots.

```python
from pathlib import Path
import sys
import numpy as np
import pandas as pd
import torch
from ml.retrieval.two_tower import POI_NUM_COLS

base=Path(sys.argv[1])
ckpt=torch.load("backend/artifacts/two_tower_fold0.pt",map_location="cpu",weights_only=False)
print("checkpoint keys",sorted(ckpt), "fold epoch dev-recall@100", [ckpt[k] for k in ("val_fold","epoch","best_dev_recall_100")])
print("configuration",ckpt["config"],"numeric feature order",POI_NUM_COLS)
print("saved mean",ckpt["num_mean"],"saved std",ckpt["num_std"])
files = {
    "historical": Path("data/gold/feat_poi_stats.parquet"),
    "current": base/"current"/"data"/"gold"/"feat_poi_stats_fold0.parquet",
}
for label, path in files.items():
    stats=pd.read_parquet(path)
    rec=stats[stats["is_recommendable"]].sort_values(["region_id","poi_id"],kind="mergesort")
    vocab=["<UNK>"]+sorted(rec["venue_schema"].dropna().unique().tolist())
    print(label,"rows",len(rec),"schema order matches checkpoint",vocab==ckpt["schema_vocab"],"region scopes",rec["region_id"].nunique())
    numeric=np.column_stack([
        rec["log_train_tourist_visits"].fillna(0).to_numpy(dtype=np.float32),
        rec["city_pop_pct_rank"].fillna(0.5).to_numpy(dtype=np.float32),
        rec["tourist_ratio"].fillna(0.2).to_numpy(dtype=np.float32),
        rec["log_google_reviews"].fillna(0).to_numpy(dtype=np.float32),
        rec["bayesian_rating"].fillna(3.98).to_numpy(dtype=np.float32),
        rec["has_google_rating"].fillna(False).to_numpy(dtype=np.float32),
        rec["log_n_checkins"].fillna(0).to_numpy(dtype=np.float32),
        rec["log_n_users"].fillna(0).to_numpy(dtype=np.float32),
        np.log1p(rec["dist_to_center_km"].fillna(5.0).clip(lower=0.0).to_numpy(dtype=np.float32)),
        rec["dest_cat_supply_share"].fillna(0).to_numpy(dtype=np.float32),
        np.log1p(rec["dest_city_total_pois"].fillna(1.0).clip(lower=1.0).to_numpy(dtype=np.float32)),
    ]).astype(np.float32)
    mean=numeric.mean(axis=0).astype(np.float32)
    std=(numeric.std(axis=0)+1e-6).astype(np.float32)
    print(label,"mean deltas",dict(zip(POI_NUM_COLS,np.round(mean-ckpt["num_mean"],8).tolist())))
    print(label,"std deltas",dict(zip(POI_NUM_COLS,np.round(std-ckpt["num_std"],8).tolist())))
try:
    torch.load("backend/artifacts/two_tower_fold0.pt",map_location="cpu",weights_only=True)
except Exception as error:
    print("restricted deserialization",type(error).__name__)
    print(next(x.strip() for x in str(error).splitlines() if "Unsupported global" in x))
```

</details>
