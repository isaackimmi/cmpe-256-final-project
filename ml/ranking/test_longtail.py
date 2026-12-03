"""Long-tail label gain, the canonical HEAD/TAIL split, and within-trip percentile features."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.ranking import train_ranker
from ml.ranking.features import RELATIVE_FEATURES, add_relative_features
from ml.ranking.inference import load_ranker, rank_candidates
from ml.ranking.longtail import tail_labels, tail_labels_from_stats
from tests.test_stage2_ranking import _poi, ranking_data  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
AUDIT_GOLD = ROOT / "data/v2/audit_snapshot/gold"


def test_head_is_smallest_prefix_reaching_half_of_region_visits():
    stats = pd.DataFrame({
        "poi_id": ["a", "b", "c", "d", "e", "x", "y", "closed"],
        "region_id": ["R"] * 5 + ["S", "S", "R"],
        "is_recommendable": [True] * 7 + [False],
        # R: visits 6, 3, 3, 0, 0 (total 12) -> head = {a} exactly reaches 50%; ties broken by poi_id.
        "log_train_tourist_visits": np.log1p([3, 6, 3, 0, 0, 1, 1, 100]),
    })
    labels = tail_labels_from_stats(stats)
    assert "closed" not in labels.index
    assert labels["is_tail"].to_dict() == {
        "b": False, "a": True, "c": True, "d": True, "e": True, "x": False, "y": True,
    }
    assert labels.loc["a", "region_total"] == pytest.approx(12.0)


@pytest.mark.skipif(not (AUDIT_GOLD / "feat_poi_stats_fold0.parquet").is_file(), reason="audit snapshot not present")
def test_matches_evaluation_tail_definition():
    sys.path.insert(0, str(ROOT / "scripts"))
    from eval_personalization import tail_labels as evaluation_tail_labels

    pd.testing.assert_frame_equal(tail_labels(AUDIT_GOLD), evaluation_tail_labels(AUDIT_GOLD))


def test_relative_features_rank_within_each_trip_and_keep_missing():
    frame = pd.DataFrame({
        "trip_id": [1, 1, 1, 1, 2, 2],
        "sem_sim_top3": np.array([0.1, 0.5, np.nan, 0.5, 0.2, 0.1], dtype="float32"),
        "sem_sim_max": np.float32(0.3), "two_tower_score": np.float32(1.0), "user_cat_share": np.float32(0.0),
    })
    out = add_relative_features(frame, ["sem_sim_top3", "pct_sem_sim_top3"])
    assert "pct_sem_sim_max" not in out and "pct_sem_sim_top3" not in frame
    assert out["pct_sem_sim_top3"].dtype == np.float32
    np.testing.assert_allclose(out["pct_sem_sim_top3"], [1 / 3, 5 / 6, np.nan, 5 / 6, 1.0, 0.5])
    # Serving scores one trip at a time without a trip_id column.
    one_trip = add_relative_features(frame[frame["trip_id"].eq(1)].drop(columns="trip_id"), list(RELATIVE_FEATURES),
                                     group=None)
    pd.testing.assert_series_equal(one_trip["pct_sem_sim_top3"], out.loc[:3, "pct_sem_sim_top3"])


def test_tail_label_gain_and_relative_features_round_trip(ranking_data, tmp_path):  # noqa: F811
    gold, path, rows = ranking_data
    run_dir = tmp_path / "run"
    train_ranker.train_and_predict(path, name="fixture_tail", gold_dir=gold, run_dir=run_dir,
                                   dataset_revision="fixture", tail_label_gain=True, relative_features=True)
    artifact = load_ranker(run_dir / "ranker.joblib")
    training = artifact["training"]
    assert training["tail_label_gain"] is True
    assert set(training["relative_features"]) == set(RELATIVE_FEATURES)
    assert artifact["features"][-len(RELATIVE_FEATURES):] == list(RELATIVE_FEATURES)
    # Fixture positives are POIs 10 and 11 with equal visits; the poi_id tie-break makes 10 HEAD and 11 TAIL.
    labels = tail_labels(gold)
    assert labels.loc[[_poi(10), _poi(11)], "is_tail"].tolist() == [False, True]
    # Training trips 100-159 alternate 10/11; trip 161 has only its POI-11 positive (no pair, not fitted).
    assert (training["label_scheme"]["positives"], training["label_scheme"]["tail_positives"]) == (61, 31)
    assert training["trips_fitted"] == 60

    preds = pd.read_parquet(run_dir / "predictions.parquet")
    baseline = pd.read_parquet(run_dir / "stage1.parquet")
    assert len(preds) == len(baseline) == (rows["fold"] == 0).sum()
    ranked = rank_candidates(path, run_dir / "ranker.joblib", gold_dir=gold, top_k=100)
    merged = ranked.merge(preds, on=["trip_id", "poi_id"], suffixes=("_inference", "_training"))
    assert len(merged) == len(preds)
    np.testing.assert_allclose(merged["score_inference"], merged["score_training"])


def test_defaults_keep_binary_labels(ranking_data, tmp_path):  # noqa: F811
    gold, path, _ = ranking_data
    train_ranker.train_and_predict(path, name="fixture_default", gold_dir=gold, run_dir=tmp_path / "run",
                                   dataset_revision="fixture")
    training = load_ranker(tmp_path / "run" / "ranker.joblib")["training"]
    assert training["tail_label_gain"] is False
    assert training["relative_features"] == {}
    assert training["label_scheme"] == {"scheme": "binary: positive 1, negative 0"}
