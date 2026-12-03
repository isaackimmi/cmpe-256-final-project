"""A sampled experiment must use the same held-out denominator for all models."""
import json

import pandas as pd

from ml import evaluate
from ml.retrieval.evaluate_hybrid_sample import benchmark
from ml.serving_assets import sha256_file


def test_unsampled_trips_do_not_dilute_the_diagnostic(tmp_path):
    gold, run = tmp_path / "gold", tmp_path / "run"
    gold.mkdir(); run.mkdir()
    pd.DataFrame({"trip_id": [1, 2, 3], "fold": [0, 0, 0], "n_target_pois": [1, 1, 1],
                  "dest_region_id": ["Q1"] * 3}).to_parquet(gold / "trips_multicity.parquet", index=False)
    pd.DataFrame({"trip_id": [1, 2, 3], "poi_id": ["p1", "p2", "p3"]}).to_parquet(gold / "trip_targets_exploded.parquet", index=False)
    pd.DataFrame({"poi_id": ["p1", "p2", "p3"], "region_id": ["Q1"] * 3,
                  "venue_schema": ["schema:Museum"] * 3, "is_recommendable": [True] * 3}).to_parquet(gold / "pois_clean.parquet", index=False)
    pd.DataFrame({"trip_id": [1, 2], "poi_id": ["p1", "p2"], "score": [1., 1.]}).to_parquet(run / "stage1.parquet", index=False)
    pd.DataFrame({"trip_id": [1, 2], "poi_id": ["p1", "p3"], "score": [1., 1.]}).to_parquet(run / "predictions.parquet", index=False)
    pd.DataFrame({"trip_id": [1, 2, 3], "poi_id": ["p1", "p2", "p3"], "fold": [0] * 3,
                  "stage1_score": [1.] * 3}).to_parquet(gold / "candidates_popularity_top100_fold0.parquet", index=False)
    (run / "manifest.json").write_text(json.dumps({"model_version": "test-only", "evaluation": {"fold": 0},
        "inputs": {role: {"file": name, "sha256": sha256_file(gold / name)} for role, name in {
            "trips": "trips_multicity.parquet", "targets": "trip_targets_exploded.parquet", "poi_catalog": "pois_clean.parquet"}.items()},
        "outputs": {name: sha256_file(run / name) for name in ("stage1.parquet", "predictions.parquet")}}))
    previous = evaluate.DATA_GOLD_DIR
    result = benchmark(gold, run, tmp_path / "report.json")
    assert evaluate.DATA_GOLD_DIR == previous
    assert all(result[name]["n_trips"] == 2 for name in ("popularity", "hybrid", "hybrid_lightgbm"))
    assert result["hybrid"]["recall_10"] == result["popularity"]["recall_10"] == 1
    assert result["hybrid_lightgbm"]["recall_10"] == .5
