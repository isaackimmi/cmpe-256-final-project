import numpy as np
import pandas as pd
import pytest

from ml.features.geo_cleanup import misplaced_mask
from ml.retrieval.sample_eval import tail_pois, tail_recall
from ml.retrieval.serving_hybrid import RRF_SETTINGS, _check_rrf
from ml.serving_assets import ArtifactError


def test_tail_is_everything_after_the_half_mass_head(tmp_path):
    visits = {"a": 50, "b": 30, "c": 20, "d": 0, "e": 10, "f": 10}
    stats = pd.DataFrame({
        "poi_id": list(visits), "region_id": ["R1"] * 4 + ["R2"] * 2,
        "is_recommendable": True, "log_train_tourist_visits": np.log1p(list(visits.values())),
    })
    stats.loc[stats.poi_id == "c", "is_recommendable"] = False
    stats.to_parquet(tmp_path / "feat_poi_stats_fold0.parquet")
    # R1 total 80: "a" (50) alone reaches half. R2 ties break by poi_id: "e" is head.
    assert tail_pois(tmp_path) == {"b", "d", "f"}


def test_tail_recall_averages_over_trips_with_tail_targets():
    preds = pd.DataFrame({"trip_id": [1, 1, 2], "poi_id": ["x", "y", "z"], "score": [2.0, 1.0, 1.0]})
    targets = pd.DataFrame({"trip_id": [1, 1, 2, 3], "poi_id": ["y", "w", "q", "h"]})
    result = tail_recall(preds, targets, {"y", "w", "q"}, ks=(1, 100))
    assert result == {"tail_trips": 2, "tail_recall_1": 0.0, "tail_recall_100": 0.25}


def test_rrf_settings_are_validated_and_default_is_unchanged():
    assert _check_rrf(dict(RRF_SETTINGS)) == RRF_SETTINGS
    assert _check_rrf({"w_pop": 0, "w_sem": 1.0, "k_rrf": 40.0}) == {"w_pop": 0.0, "w_sem": 1.0, "k_rrf": 40.0}
    for bad in ({"w_pop": -1, "w_sem": 0.1, "k_rrf": 40}, {"w_pop": 0.1, "w_sem": 0.1, "k_rrf": 0},
                {"w_pop": 0.1, "w_sem": float("nan"), "k_rrf": 40}, {"w_pop": 0.1, "w_sem": 0.1}, None):
        with pytest.raises(ArtifactError):
            _check_rrf(bad)


def test_geo_cleanup_flags_only_far_recommendable_pois():
    catalog = pd.DataFrame({
        "poi_id": list("abcde"), "region_id": ["R"] * 5, "is_recommendable": [True, True, True, True, False],
        "lat": [34.70, 34.69, 34.68, 1.46, 1.46], "lon": [135.50, 135.49, 135.52, 103.76, 103.76],
    })
    assert misplaced_mask(catalog, 300).tolist() == [False, False, False, True, False]
