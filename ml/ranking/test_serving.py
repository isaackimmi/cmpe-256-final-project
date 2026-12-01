"""Stage 1 handoff and planner response checks using controlled fixtures."""

from __future__ import annotations

import json

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

from ml.ranking import serving
from ml.ranking.features import CANDIDATE_SCHEMA_VERSION, POI_DEFAULTS, PREPROCESSING
from ml.ranking.inference import MODEL_FORMAT_VERSION


@pytest.fixture
def planner_data(tmp_path):
    places = [
        (f"poi-{i:03}", "Qdest", "schema:ArtMuseum" if i < 50 else "schema:Park", 1.0, float(i), True)
        for i in range(100)
    ]
    places.extend([
        ("past-art", "Qhistory", "schema:ArtMuseum", 10.0, 10.0, True),
        ("past-park", "Qother", "schema:Park", 10.0, 10.0, True),
        ("bad-coordinates", "Qdest", "schema:ArtMuseum", None, None, True),
        ("closed", "Qdest", "schema:Park", 1.0, 20.0, False),
        ("east", "Qdest", "schema:ArtMuseum", 1.0, 179.0, True),
        ("west", "Qdest", "schema:Park", 1.0, -179.0, True),
    ])
    catalog = pd.DataFrame(places, columns=["poi_id", "region_id", "venue_schema", "lat", "lon", "is_recommendable"])
    catalog["name"] = catalog["poi_id"].str.title()
    catalog["city_name"] = "Example"
    catalog["google_num_reviews"] = 0
    catalog.to_parquet(tmp_path / "pois_clean.parquet", index=False)
    # Use the actual producer's fields and types, including its extra offline context.
    candidates = pd.DataFrame({
        "trip_id": 7, "user_id": 3, "fold": 0, "dest_region_id": "Qdest", "dest_month": 6,
        "n_history_cities": 1, "n_history_pois": 3,
        "poi_id": [f"poi-{i:03}" for i in range(100)],
        "stage1_score": 1.0 / np.arange(1, 101), "stage1_rank": np.arange(1, 101),
    })
    return tmp_path, catalog, candidates


def result_ids(response):
    return [item["id"] for item in response["results"]]


def test_cold_start_returns_top_ten_from_one_hundred(planner_data):
    gold, _, candidates = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold)
    request = {"tripworld_region_id": "Qdest", "visited_place_ids": []}
    out = ranker.rank_request(request, candidates.sample(frac=1, random_state=42))
    assert out["model_version"] == serving.FALLBACK_VERSION
    assert result_ids(out) == [f"poi-{i:03}" for i in range(10)]
    assert [item["rank"] for item in out["results"]] == list(range(1, 11))
    assert all(item["tripworld_region_id"] == "Qdest" for item in out["results"])
    assert set(out["results"][0]) == {
        "id", "name", "tripworld_region_id", "lat", "lng", "locality", "category", "rank", "explanation",
    }
    assert json.loads(json.dumps(out, allow_nan=False)) == out


def test_filters_bounds_already_visited_and_invalid_rows(planner_data):
    gold, _, _ = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold)
    candidates = pd.DataFrame({"poi_id": [
        "east", "west", "west", "poi-000", "past-art", "bad-coordinates", "closed", "missing", None, 23,
    ]})
    request = {
        "destination_region_id": "Qdest", "visited_place_ids": ["east", "unknown"],
        "bounds": {"west": 170, "south": 0, "east": -170, "north": 2},
    }
    out = ranker.rank_request(request, candidates)
    assert result_ids(out) == ["west"]
    assert out["results"][0]["lng"] == -179.0
    assert out["results"][0]["rank"] == 1
    assert ranker.rank_request({**request, "visited_place_ids": ["east", "west"]}, candidates)["results"] == []


def test_non_model_history_and_explicit_preferences_change_results(planner_data):
    gold, _, candidates = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold, gold / "missing.joblib")
    request = {"tripworld_region_id": "Qdest"}
    art = ranker.rank_request({**request, "visited_place_ids": ["past-art", "past-art", None]}, candidates)
    parks = ranker.rank_request({**request, "visited_place_ids": ["past-park"]}, candidates)
    preferred = ranker.rank_request({**request, "preferred_categories": ["schema:Park"]}, candidates)
    assert art["results"][0]["id"] == "poi-000"
    assert parks["results"][0]["id"] == preferred["results"][0]["id"] == "poi-050"
    assert art["results"][0]["explanation"] == "Your past visits include this type of place."
    assert preferred["results"][0]["explanation"] == "Matches a category you selected."
    assert "model unavailable" in ranker.model_status


def test_measured_stage1_strategy_preserves_score_order_and_ties(planner_data):
    gold, _, candidates = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold)
    rows = candidates.iloc[[50, 1, 0]].assign(stage1_score=[0.4, 0.5, 0.5])
    out = ranker.rank_request({"tripworld_region_id": "Qdest", "visited_place_ids": ["past-park"]},
                              rows, strategy="stage1")
    assert out["model_version"] == "stage1-popularity-score"
    assert result_ids(out) == ["poi-000", "poi-001", "poi-050"]


def test_duplicate_with_missing_rank_and_bad_numeric_signals(planner_data):
    gold, _, _ = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold)
    rows = pd.DataFrame({
        "poi_id": ["poi-000", "poi-000", "poi-001", "poi-002", "poi-003"],
        "stage1_rank": [None, 1, 2, -2, 4], "stage1_score": [999, 3, 2, "bad", float("inf")],
        "dest_region_id": [None, "Qdest", "Qdest", "Qdest", "Qwrong"],
    })
    out = ranker.rank_request({"tripworld_region_id": "Qdest"}, rows)
    assert result_ids(out) == ["poi-000", "poi-001", "poi-002"]


def test_empty_and_malformed_requests(planner_data):
    gold, _, candidates = planner_data
    ranker = serving.RecommendationRanker.from_gold(gold)
    request = {"tripworld_region_id": "Qdest"}
    assert ranker.rank_request(request, pd.DataFrame())["results"] == []
    with pytest.raises(ValueError, match="destination"):
        ranker.rank_request({}, candidates)
    with pytest.raises(ValueError, match="poi_id"):
        ranker.rank_request(request, pd.DataFrame({"not_id": ["x"]}))
    with pytest.raises(ValueError, match="one request"):
        ranker.rank_request(request, pd.concat([candidates, candidates.assign(trip_id=8)]))
    with pytest.raises(ValueError, match="dest_month"):
        ranker.rank_request({**request, "dest_month": 13}, candidates)
    with pytest.raises(ValueError, match="bounds.west"):
        ranker.rank_request({**request, "bounds": {"west": float("nan")}}, candidates)
    with pytest.raises(ValueError, match="visited_place_ids"):
        ranker.rank_request({**request, "visited_place_ids": "past-art"}, candidates)


def test_loaded_model_uses_history_and_explains_ranked_places(planner_data, monkeypatch):
    gold, catalog, candidates = planner_data
    features = [
        "user_cat_share", "stage1_score", "sem_sim_mean", "sem_stage1a_score", "avg_hist_supply_share",
        "opportunity_lift", "user_prior_travel_cat_visits", "n_history_cities", "n_history_pois",
    ]
    training = pd.DataFrame({
        "user_cat_share": np.tile([0.0, 1.0], 30),
        "stage1_score": np.tile([0.5, 0.5], 30),
    }).reindex(columns=features, fill_value=0.0)
    model = lgb.LGBMRanker(n_estimators=10, min_child_samples=1, n_jobs=1, verbosity=-1)
    model.fit(training, np.tile([0, 1], 30), group=[2] * 30)
    artifact = gold / "example.joblib"
    joblib.dump({
        "model": model, "features": features, "format_version": MODEL_FORMAT_VERSION,
        "candidate_schema_version": CANDIDATE_SCHEMA_VERSION, "model_version": "fixture-hybrid",
        "preprocessing": PREPROCESSING, "evaluation": {"fold": 0},
        "training": {"retrieval_mode": "hybrid"},
    }, artifact)
    catalog[["poi_id"]].assign(**POI_DEFAULTS).to_parquet(gold / "feat_poi_stats_fold0.parquet", index=False)
    ranker = serving.RecommendationRanker.from_gold(gold, artifact)
    hybrid = candidates.assign(sem_sim_mean=0.0, sem_sim_max=0.0, sem_sim_top3=0.0, two_tower_score=0.0)
    request = {"tripworld_region_id": "Qdest", "dest_month": 6}
    art = ranker.rank_request({**request, "visited_place_ids": ["past-art"]}, hybrid, retrieval_mode="hybrid")
    parks = ranker.rank_request({**request, "visited_place_ids": ["past-park"]}, hybrid, retrieval_mode="hybrid")
    assert ranker.model_status == "loaded"
    assert art["model_version"] == parks["model_version"] == "fixture-hybrid"
    assert result_ids(art) == [f"poi-{i:03}" for i in range(10)]
    assert result_ids(parks) == [f"poi-{i:03}" for i in range(50, 60)]
    assert parks["results"][0]["explanation"] == "Your past visits include this type of place."
    assert ranker.rank_request(request, hybrid, retrieval_mode="hybrid")["model_version"] == serving.FALLBACK_VERSION
    assert ranker.rank_request({**request, "visited_place_ids": ["past-art"]}, candidates)["model_version"] == serving.FALLBACK_VERSION

    captured = {}
    score = serving.predict_scores

    def capture(model, rows, feature_names):
        captured.update(rows[feature_names].loc["poi-000"].to_dict())
        return score(model, rows, feature_names)

    monkeypatch.setattr(serving, "predict_scores", capture)
    ranker.rank_request(
        {**request, "visited_place_ids": ["past-art", "past-park"], "home_region_id": "Qhistory"},
        hybrid.assign(sem_sim_mean=0.4, sem_sim_top3=0.6, sem_sim_max=0.7, label=999),
        retrieval_mode="hybrid",
    )
    assert captured == pytest.approx({
        "user_cat_share": 0.5, "stage1_score": 1.0, "sem_sim_mean": 0.4, "sem_stage1a_score": 0.5,
        "avg_hist_supply_share": 0.5, "opportunity_lift": 0.5 / 0.505, "user_prior_travel_cat_visits": 0,
        "n_history_cities": 2, "n_history_pois": 2,
    })


def test_unreadable_model_and_stats_fall_back(planner_data):
    gold, _, candidates = planner_data
    (gold / "corrupt.joblib").write_bytes(b"invalid model file")
    (gold / "feat_poi_stats_fold0.parquet").write_bytes(b"invalid stats file")
    ranker = serving.RecommendationRanker.from_gold(gold, gold / "corrupt.joblib")
    response = ranker.rank_request({"tripworld_region_id": "Qdest", "visited_place_ids": ["past-art"]}, candidates)
    assert response["model_version"] == serving.FALLBACK_VERSION
    assert len(response["results"]) == 10
