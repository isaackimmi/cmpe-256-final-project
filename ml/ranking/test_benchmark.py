"""Check training isolation and same-candidate evaluation with a tiny Gold snapshot."""

from __future__ import annotations

import json
import subprocess
import sys

import pandas as pd
import pytest

from ml.ranking import inference, train_ranker
from ml.ranking.features import POI_DEFAULTS, TASTE_DEFAULTS, sha256_file


@pytest.fixture
def benchmark_data(tmp_path):
    gold = tmp_path / "gold"
    gold.mkdir()
    trips = pd.DataFrame({
        "trip_id": [1, 2, 3, 4], "user_id": [101, 200, 200, 201], "fold": [0, 1, 1, 1],
        "dest_region_id": "Qdest", "dest_month": 6, "n_history_cities": 1, "n_history_pois": 3,
        "n_target_pois": 1,
    })
    catalog = pd.DataFrame({
        "poi_id": ["p1", "p2"], "region_id": "Qdest", "venue_schema": ["Park", "Museum"],
        "is_recommendable": True, "name": ["Park", "Museum"], "lat": 1.0, "lon": 2.0,
    })
    stats = catalog[["poi_id"]].assign(**POI_DEFAULTS).assign(
        train_tourist_visits=[0, 3], log_train_tourist_visits=[0.0, 1.3862943611198906],
    )
    taste = trips[["trip_id"]].assign(venue_schema="Museum", **TASTE_DEFAULTS)
    targets = trips[["trip_id", "fold", "user_id"]].assign(poi_id="p2")
    candidates = trips.drop(columns="n_target_pois").merge(pd.DataFrame({
        "poi_id": ["p1", "p2"], "stage1_rank": [1, 2], "stage1_score": [1.0, 0.5],
    }), how="cross")
    candidate_file = gold / "candidates_popularity_top100_fold0.parquet"
    for file, table in {
        candidate_file.name: candidates,
        "pois_clean.parquet": catalog,
        "trips_multicity.parquet": trips,
        "cv_folds.parquet": trips[["user_id", "fold"]].drop_duplicates(),
        "trip_targets_exploded.parquet": targets,
        "feat_poi_stats_fold0.parquet": stats,
        "feat_user_locality_taste.parquet": taste,
    }.items():
        table.to_parquet(gold / file, index=False)
    return gold, candidate_file


def test_target_popularity_excludes_all_trips_of_the_training_user(benchmark_data):
    gold, candidates = benchmark_data
    train, val, features = train_ranker.load_joined_matrix(candidates, 0, gold_dir=gold)
    assert "n_target_pois" not in features
    by_trip = train[train["poi_id"] == "p2"].set_index("trip_id")["log_train_tourist_visits"]
    assert by_trip.to_dict() == pytest.approx({2: 0.69314718, 3: 0.69314718, 4: 1.09861229})
    assert val.loc[val["poi_id"] == "p2", "log_train_tourist_visits"].item() == pytest.approx(1.38629436)


def test_rejects_log_popularity_that_includes_extra_targets(benchmark_data):
    gold, candidates = benchmark_data
    path = gold / "feat_poi_stats_fold0.parquet"
    table = pd.read_parquet(path).assign(log_train_tourist_visits=99.0)
    table.to_parquet(path, index=False)
    with pytest.raises(ValueError, match="tourist counts outside held-out fold"):
        train_ranker.load_joined_matrix(candidates, 0, gold_dir=gold)


def test_run_bundle_scores_same_candidates_and_detects_drift(benchmark_data, tmp_path, monkeypatch):
    gold, candidates = benchmark_data
    run = tmp_path / "experiment"
    monkeypatch.setattr(train_ranker, "PREDICTION_BATCH_ROWS", 1)
    predictions = train_ranker.train_and_predict(
        candidates, gold_dir=gold, run_dir=run, name="fixture-model", threads=1,
        dataset_revision="fixture-data", exclude_features=("stage1_score",),
    )
    assert predictions == run / "predictions.parquet"
    assert {path.name for path in run.iterdir()} == {"stage1.parquet", "predictions.parquet", "ranker.joblib", "manifest.json"}
    manifest = json.loads((run / "manifest.json").read_text())
    assert manifest["dataset_revision"] == "fixture-data"
    assert manifest["training"]["retrieval_mode"] == "popularity"
    assert manifest["training"]["excluded_features"] == ["stage1_score"]
    assert manifest["inputs"]["candidates"]["sha256"] == sha256_file(candidates)
    assert "stage1_score" not in inference.load_ranker(run / "ranker.joblib")["features"]
    baseline = pd.read_parquet(run / "stage1.parquet")
    pd.testing.assert_frame_equal(baseline.drop(columns="score"), pd.read_parquet(predictions).drop(columns="score"))
    assert baseline["score"].tolist() == [1.0, 0.5]
    top = inference.rank_candidates(candidates, run / "ranker.joblib", gold_dir=gold, trip_id=1)
    assert set(top["poi_id"]) == {"p1", "p2"}

    command = [sys.executable, "-m", "ml.ranking.benchmark", "--run-dir", str(run), "--gold-dir", str(gold)]
    completed = subprocess.run(command, capture_output=True, text=True, check=True)
    metrics = json.loads(completed.stdout)
    assert metrics["stage1"]["n_trips"] == metrics["stage2"]["n_trips"] == 1
    assert metrics["stage1"]["ndcg_10"] == pytest.approx(0.63093)
    with pytest.raises(FileExistsError, match="already exists"):
        train_ranker.train_and_predict(candidates, gold_dir=gold, run_dir=run)

    path = gold / "feat_poi_stats_fold0.parquet"
    pd.read_parquet(path).assign(log_google_reviews=1.0).to_parquet(path, index=False)
    with pytest.raises(ValueError, match="differs from the model"):
        inference.rank_candidates(candidates, run / "ranker.joblib", gold_dir=gold, trip_id=1)

    (run / "stage1.parquet").write_bytes(b"unpublished content")
    rejected = subprocess.run(command, capture_output=True, text=True)
    assert rejected.returncode == 1
    assert "differs from the run manifest" in rejected.stderr
