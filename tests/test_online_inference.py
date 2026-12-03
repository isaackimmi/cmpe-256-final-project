"""Synthetic contract tests and opt-in tests with the real diagnostic bundles."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

from ml.ranking import online
from ml.ranking.features import CANDIDATE_SCHEMA_VERSION, POI_DEFAULTS, PREPROCESSING
from ml.ranking.inference import MODEL_FORMAT_VERSION
from ml.ranking.online import OnlineRecommender, UnsupportedDestination
from ml.serving_assets import ArtifactError, sha256_file


DESTINATIONS = {"Q1", "Q2", "Q3", "Q4"}
PARK = {"tripworld_region_id": "Q1", "visited_place_ids": ["past-park"]}
ART = {"tripworld_region_id": "Q1", "visited_place_ids": ["past-museum"]}


def _write_bundle(root, catalog_path, stats_path, *, mode="popularity"):
    features = ["stage1_score", "user_cat_share", "user_cat_visits", "n_history_cities", "n_history_pois"]
    if mode == "hybrid":
        features.extend(["sem_stage1a_score", "two_tower_score"])
    training = pd.DataFrame(np.zeros((60, len(features)), dtype=np.float32), columns=features)
    training["user_cat_share"] = np.tile(np.array([0, 1], dtype=np.float32), 30)
    model = lgb.LGBMRanker(objective="lambdarank", n_estimators=10, min_child_samples=1, n_jobs=1, verbosity=-1)
    model.fit(training, np.tile([0, 1], 30), group=[2] * 30)
    metadata = {
        "features": features, "format_version": MODEL_FORMAT_VERSION, "candidate_schema_version": CANDIDATE_SCHEMA_VERSION,
        "model_version": f"test-{mode}", "preprocessing": PREPROCESSING, "training": {"retrieval_mode": mode},
        "evaluation": {"fold": 0}, "dataset_revision": "test-data",
        "inputs": {role: {"file": path.name, "sha256": sha256_file(path)}
                   for role, path in {"poi_catalog": catalog_path, "poi_stats": stats_path}.items()},
    }
    metadata["inputs"]["candidates"] = {"file": "fixture.parquet", "sha256": "a" * 64}
    root.mkdir()
    joblib.dump({**metadata, "model": model}, root / "ranker.joblib")
    metadata["outputs"] = {"ranker.joblib": sha256_file(root / "ranker.joblib")}
    (root / "manifest.json").write_text(json.dumps(metadata))
    return root


@pytest.fixture
def fixture_files(tmp_path):
    def place(poi_id, region, category, *, recommendable=True, noise=False, lng=1.0):
        return {"poi_id": poi_id, "region_id": region, "venue_schema": category,
                "is_recommendable": recommendable, "is_noise": noise, "lat": 0.0, "lon": lng,
                "google_rating": 4.0, "google_num_reviews": 10, "n_checkins": 20}

    records = [place(f"poi-{i:03}", "Q1", "schema:Park" if i < 50 else "schema:Museum",
                     lng={98: 179.5, 99: -179.5}.get(i, 1.0)) for i in range(110)]
    records.extend([
        place("past-park", "Q2", "schema:Park"), place("other-park", "Q3", "schema:Park"),
        place("past-museum", "Q3", "schema:Museum"), place("closed", "Q1", "schema:Park", recommendable=False),
        place("noise", "Q2", "schema:TrainStation", recommendable=False, noise=True),
        place("no-category", "Q2", None, recommendable=False),
    ])
    catalog = pd.DataFrame(records)
    stats = catalog[["poi_id"]].assign(train_tourist_visits=2, log_n_checkins=np.log1p(5))
    gold = tmp_path / "gold"
    gold.mkdir()
    catalog_path = gold / "pois_clean.parquet"
    stats_path = gold / "feat_poi_stats_fold0.parquet"
    catalog.to_parquet(catalog_path, index=False)
    stats.to_parquet(stats_path, index=False)
    run_dir = _write_bundle(tmp_path / "run", catalog_path, stats_path)
    return gold, run_dir


@pytest.fixture
def engine(fixture_files):
    gold, run_dir = fixture_files
    return OnlineRecommender.from_bundle(run_dir, gold, DESTINATIONS)


def ids(pool):
    return [row.place["id"] for row in pool.candidates]


def test_full_pool_uses_the_visitor_ids_and_strict_feature_order(engine, monkeypatch):
    predict = online.predict_scores
    matrices = []

    def capture(model, rows, features):
        assert list(rows.columns) == features == model.feature_name_
        assert rows.dtypes.eq(np.dtype("float32")).all()
        matrices.append(rows.copy())
        return predict(model, rows, features)

    monkeypatch.setattr(online, "predict_scores", capture)
    parks = engine.score({**PARK, "visited_place_ids": ["past-park", "other-park", "past-park", "poi-003", "noise", "no-category"]})
    museums = engine.score(ART)
    assert len(parks.candidates) == len(museums.candidates) == 100
    assert "poi-003" not in ids(parks) and "closed" not in ids(parks)
    assert ids(parks)[:2] == ["poi-000", "poi-001"]
    assert ids(museums)[:2] == ["poi-050", "poi-051"]
    assert all(item.place["tripworld_region_id"] == "Q1" for item in parks.candidates)
    assert all(np.isfinite(item.raw_model_score) for item in parks.candidates)
    assert matrices[0].loc["poi-000", ["user_cat_visits", "user_cat_share", "n_history_pois", "n_history_cities"]].tolist() == [2, 1, 2, 2]
    assert matrices[1].at["poi-000", "user_cat_share"] == 0
    assert matrices[1].at["poi-050", "user_cat_share"] == 1


@pytest.mark.parametrize("visited", [[], ["poi-000"], ["noise", "no-category"]])
def test_empty_usable_history_returns_explicit_stage1_prior_policy(engine, visited):
    pool = engine.score({**PARK, "visited_place_ids": visited})
    assert pool.model_version == pool.retrieval_version == "stage1-popularity-score"
    assert len(pool.candidates) == 100
    assert all(row.raw_model_score is None for row in pool.candidates)
    assert set(visited).isdisjoint(ids(pool))


def test_bounds_and_external_order_leave_the_raw_pool_unchanged(engine):
    pool = engine.score(PARK)
    assert "poi-098" in ids(pool) and "poi-098" not in ids(pool)[:10]
    bounds = {"west": 179, "east": -179, "south": 0, "north": 1}
    visible = pool.select(bounds, ordered_ids=list(reversed(ids(pool))))
    assert [row["id"] for row in visible["results"]] == ["poi-099", "poi-098"]
    assert [row["rank"] for row in visible["results"]] == [1, 2]
    assert all("raw_model_score" not in row for row in visible["results"])
    assert engine.recommend({**PARK, "bounds": bounds}) == pool.select(bounds)
    assert engine.recommend({**PARK, "bounds": {**bounds, "south": 0.1}})["results"] == []
    assert engine.score({**PARK, "bounds": bounds}) == pool
    with pytest.raises(ValueError, match="scored pool"):
        pool.select(ordered_ids=["unknown"])
    with pytest.raises(ValueError, match="at or below"):
        pool.select({**bounds, "south": 10})
    with pytest.raises(TypeError):
        pool.candidates[0].place["name"] = "overwritten"


def test_request_isolation_duplicate_and_input_order(engine):
    parks = engine.score(PARK)
    museums = engine.score(ART)
    mixed = engine.score({**PARK, "visited_place_ids": ["past-park", "past-museum"]})
    requests = [ART, {**PARK, "visited_place_ids": ["past-park", "past-park"]},
                {**ART, "visited_place_ids": ("past-museum", "past-park", "past-museum")}, PARK]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(engine.score, requests)) == [museums, parks, mixed, parks]


@pytest.mark.parametrize(("request_data", "error", "message"), [
    ({"tripworld_region_id": "Q4"}, UnsupportedDestination, "does not cover"),
    ({"tripworld_region_id": "Q999"}, ValueError, "Unknown destination"),
    ({**PARK, "visited_place_ids": ["past-park", "unknown"]}, ValueError, "Unknown past place"),
    ({**PARK, "visited_place_ids": "past-park"}, ValueError, "collection"),
    ({**PARK, "visited_place_ids": [0]}, ValueError, "collection"),
    ({**PARK, "dest_month": True}, ValueError, "dest_month"),
    ({**PARK, "home_region_id": "unknown"}, ValueError, "Unknown home region"),
])
def test_invalid_and_unsupported_requests(engine, request_data, error, message):
    with pytest.raises(error, match=message):
        engine.score(request_data)


def test_nonfinite_predictions_fail_explicitly(engine, monkeypatch):
    model = engine._artifact["model"]
    monkeypatch.setattr(model, "predict", lambda matrix, **kw: np.full(len(matrix), np.nan))
    with pytest.raises(ArtifactError, match="finite score"):
        engine.score(PARK)


def test_missing_assets_and_changed_snapshot(fixture_files, tmp_path):
    gold, run_dir = fixture_files
    with pytest.raises(ArtifactError, match="manifest.json"):
        OnlineRecommender.from_bundle(tmp_path / "absent", gold, DESTINATIONS)
    with pytest.raises(ArtifactError, match="hybrid manifest"):
        OnlineRecommender.from_bundle(run_dir, gold, DESTINATIONS, hybrid_manifest=tmp_path / "absent.json")
    stats = gold / "feat_poi_stats_fold0.parquet"
    stats.write_bytes(b"incorrect snapshot")
    with pytest.raises(ArtifactError, match="feat_poi_stats_fold0.parquet.*SHA-256"):
        OnlineRecommender.from_bundle(run_dir, gold, DESTINATIONS)
    stats.unlink()
    with pytest.raises(ArtifactError, match="Cannot read serving asset.*feat_poi_stats_fold0"):
        OnlineRecommender.from_bundle(run_dir, gold, DESTINATIONS)


def test_ordered_metadata_and_parquet_dtypes_are_rejected(fixture_files, tmp_path):
    gold, run_dir = fixture_files
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["features"].reverse()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ArtifactError, match="metadata differs"):
        OnlineRecommender.from_bundle(run_dir, gold, DESTINATIONS)
    catalog = gold / "pois_clean.parquet"
    stats = gold / "feat_poi_stats_fold0.parquet"
    pd.read_parquet(stats).assign(log_n_checkins="not numeric").to_parquet(stats, index=False)
    invalid = _write_bundle(tmp_path / "wrong-dtype", catalog, stats)
    with pytest.raises(ArtifactError, match="column log_n_checkins must be number"):
        OnlineRecommender.from_bundle(invalid, gold, DESTINATIONS)


def test_tracked_legacy_joblib_cannot_serve(tmp_path):
    path = Path(__file__).resolve().parents[1] / "backend/artifacts/lgbm_locality_v1_fold0.joblib"
    (tmp_path / "ranker.joblib").symlink_to(path)
    (tmp_path / "manifest.json").write_text(json.dumps({"outputs": {"ranker.joblib": sha256_file(path)}}))
    with pytest.raises(ArtifactError, match="Model feature names and ordering"):
        OnlineRecommender.from_bundle(tmp_path, tmp_path, DESTINATIONS)


def test_fixture_hybrid_mode_requires_matched_assets_and_explicit_context(fixture_files, tmp_path):
    torch = pytest.importorskip("torch")
    from ml.retrieval.two_tower import POI_NUM_COLS, LocalityTwoTower

    gold, _ = fixture_files
    catalog_path = gold / "pois_clean.parquet"
    stats_path = gold / "feat_poi_stats_fold0.parquet"
    stats = pd.read_parquet(stats_path)
    defaults = {key: value for key, value in POI_DEFAULTS.items() if key not in stats}
    defaults["has_google_rating"] = True
    stats.assign(**defaults).to_parquet(stats_path, index=False)
    bundle = _write_bundle(tmp_path / "hybrid-run", catalog_path, stats_path, mode="hybrid")
    with pytest.raises(ArtifactError, match="hybrid manifest"):
        OnlineRecommender.from_bundle(bundle, gold, DESTINATIONS)

    files = {"checkpoint": "tower.pt", "embedding_ids": "ids.parquet", "embeddings": "vectors.npy"}
    ids_table = pd.read_parquet(catalog_path, columns=["poi_id"])
    ids_table.to_parquet(tmp_path / files["embedding_ids"], index=False)
    np.save(tmp_path / files["embeddings"], np.tile(np.array([1, 0, 0, 0], dtype=np.float32), (len(ids_table), 1)))
    vocab = ["<UNK>", "schema:Museum", "schema:Park"]
    config = {"sem_dim": 4, "n_schemas": len(vocab), "poi_num_dim": len(POI_NUM_COLS), "ctx_num_dim": 6, "out_dim": 4}
    with torch.random.fork_rng():
        torch.manual_seed(1)
        state = LocalityTwoTower(**config).state_dict()
    torch.save({"config": config, "state_dict": state, "schema_vocab": vocab, "val_fold": 0,
                "num_mean": np.zeros(len(POI_NUM_COLS), dtype=np.float32),
                "num_std": np.ones(len(POI_NUM_COLS), dtype=np.float32)}, tmp_path / files["checkpoint"])

    manifest = {"format_version": 1, "algorithm": "two-tower-rrf-v1", "model_version": "test-two-tower",
                "dataset_revision": "test-data", "val_fold": 0, "poi_catalog_sha256": sha256_file(catalog_path),
                "poi_stats_sha256": sha256_file(stats_path), "encoder_version": "test-encoder",
                "rrf": {"w_pop": 0.4, "w_sem": 0.05, "k_rrf": 40.0}, "destinations": ["Q1"],
                "files": {role: {"file": file, "sha256": sha256_file(tmp_path / file)} for role, file in files.items()}}
    manifest_path = tmp_path / "hybrid.json"
    manifest_path.write_text(json.dumps({**manifest, "candidates_sha256": "b" * 64}))
    with pytest.raises(ArtifactError, match="training candidate export"):
        OnlineRecommender.from_bundle(bundle, gold, DESTINATIONS, hybrid_manifest=manifest_path)
    manifest_path.write_text(json.dumps({**manifest, "candidates_sha256": "a" * 64}))
    hybrid = OnlineRecommender.from_bundle(bundle, gold, DESTINATIONS, hybrid_manifest=manifest_path)
    with pytest.raises(ValueError, match="require dest_month"):
        hybrid.score(PARK)
    with pytest.raises(ValueError, match="require home_region_id"):
        hybrid.score({**PARK, "dest_month": 6})
    assert hybrid.score({"tripworld_region_id": "Q1"}).model_version == "stage1-popularity-score"
    with pytest.raises(UnsupportedDestination):
        hybrid.score({**PARK, "tripworld_region_id": "Q2"})
    pool = hybrid.score({**PARK, "dest_month": 6, "home_region_id": "Q2"})
    assert pool.model_version == "test-hybrid" and pool.retrieval_version == "test-two-tower"
    assert len(pool.candidates) == 100 and all(np.isfinite(item.raw_model_score) for item in pool.candidates)

    wrong_vectors = tmp_path / "wrong-vectors.npy"
    np.save(wrong_vectors, np.ones((len(ids_table), 4), dtype=np.float64))
    manifest["files"]["embeddings"] = {"file": wrong_vectors.name, "sha256": sha256_file(wrong_vectors)}
    manifest_path.write_text(json.dumps({**manifest, "candidates_sha256": "a" * 64}))
    with pytest.raises(ArtifactError, match="float32 dtype"):
        OnlineRecommender.from_bundle(bundle, gold, DESTINATIONS, hybrid_manifest=manifest_path)


def _real_paths(*names):
    paths = tuple(os.environ.get(name) for name in names)
    if not any(paths):
        pytest.skip(f"Set {', '.join(names)} to run the real-asset probe.")
    assert all(paths), f"Set every required real-asset path: {', '.join(names)}"
    return tuple(Path(path) for path in paths)


PARK_POIS = ("foursquare:4d52bfb4e02754813108b8b6", "foursquare:4b7ffcd1f964a520e94830e3",
            "foursquare:4ac518cdf964a520f2a520e3")
CULTURE_POIS = ("foursquare:4ae2d9f8f964a5208d8f21e3", "foursquare:4ac518d2f964a5203da720e3",
               "foursquare:4ac518cdf964a520e6a520e3")


def test_real_popularity_and_lightgbm_pipeline():
    gold, run_dir = _real_paths("TRIPWORLD_TEST_GOLD", "TRIPWORLD_TEST_RANKER")
    db_path = Path(__file__).resolve().parents[1] / "backend/artifacts/tripworld_destinations.sqlite"
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as connection:
        regions = [row[0] for row in connection.execute("SELECT region_id FROM destinations")]
    recommender = OnlineRecommender.from_bundle(run_dir, gold, regions)
    destination = {"tripworld_region_id": "Q60"}
    parks = recommender.score({**destination, "visited_place_ids": PARK_POIS})
    culture = recommender.score({**destination, "visited_place_ids": CULTURE_POIS})
    import os
    assert parks.model_version == culture.model_version == os.getenv(
        "TRIPWORLD_TEST_MODEL_VERSION", "lgbm_planner_popularity_diagnostic_v1")
    assert set(ids(parks)) == set(ids(culture)) and len(parks.candidates) == 100
    assert ids(parks)[:10] != ids(culture)[:10]
    assert all(np.isfinite(item.raw_model_score) for item in (*parks.candidates, *culture.candidates))
    assert recommender.score({**destination, "visited_place_ids": list(reversed(PARK_POIS))}) == parks

    exported = pd.read_parquet(gold / "candidates_popularity_top100_fold0.parquet",
                               filters=[("fold", "==", 0), ("dest_region_id", "==", "Q60")])
    expected = exported[exported.trip_id == exported.trip_id.iloc[0]].sort_values("stage1_rank")
    actual = sorted(parks.candidates, key=lambda item: item.stage1_rank)
    assert [item.place["id"] for item in actual] == expected.poi_id.tolist()
    assert [item.stage1_score for item in actual] == pytest.approx(expected.stage1_score.tolist())


def test_real_two_tower_hybrid_retrieval():
    gold, manifest = _real_paths("TRIPWORLD_TEST_HISTORICAL_GOLD", "TRIPWORLD_TEST_HYBRID_MANIFEST")
    from ml.retrieval.serving import load_poi_tables
    from ml.retrieval.serving_hybrid import HybridRetriever
    from ml.serving_assets import FeatureSnapshot

    metadata = json.loads(manifest.read_text())
    snapshot = FeatureSnapshot(metadata["dataset_revision"], metadata["val_fold"],
                               metadata["poi_catalog_sha256"], metadata["poi_stats_sha256"])
    catalog, stats = load_poi_tables(gold / "pois_clean.parquet", gold / "feat_poi_stats.parquet", snapshot, hybrid=True)
    hybrid = HybridRetriever.load(manifest, catalog, stats, snapshot)
    by_id = catalog.set_index("poi_id")
    parks = hybrid.retrieve("Q60", PARK_POIS, by_id.loc[sorted(PARK_POIS)], month=6, home_region="Q84")
    culture = hybrid.retrieve("Q60", CULTURE_POIS, by_id.loc[sorted(CULTURE_POIS)], month=6, home_region="Q84")
    assert len(parks) == len(culture) == 100
    assert parks.poi_id.head(10).tolist() != culture.poi_id.head(10).tolist()
    assert parks.dest_region_id.eq("Q60").all()
    assert parks.poi_id.is_unique and parks.stage1_rank.tolist() == list(range(1, 101))
    assert np.isfinite(parks[["stage1_score", "two_tower_score", "sem_sim_top3"]]).all().all()
    visited = {parks.poi_id.iloc[0], *PARK_POIS}
    refilled = hybrid.retrieve("Q60", visited, by_id.loc[sorted(PARK_POIS)], month=6, home_region="Q84")
    assert len(refilled) == 100 and visited.isdisjoint(refilled.poi_id)
