"""Opt-in tests for the generated full semantic + frozen Two-Tower + ranking run.

Set TRIPWORLD_TEST_LOCAL_HYBRID to the build's data directory. These tests never
substitute fixtures for retrieval, features, model scoring, or HTTP responses.
"""
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from backend.destination_catalog import Catalog
from ml.ranking.online import OnlineRecommender
from ml.serving_assets import sha256_file


@pytest.fixture(scope="module")
def real_hybrid():
    configured = os.environ.get("TRIPWORLD_TEST_LOCAL_HYBRID")
    if not configured:
        pytest.skip("Set TRIPWORLD_TEST_LOCAL_HYBRID to the generated data directory")
    root = Path(configured)
    run = root / "hybrid-ranking-run"
    metadata = json.loads((run / "manifest.json").read_text())
    with Catalog() as catalog:
        adapter = OnlineRecommender.from_bundle(run, root / "gold", catalog.region_ids(),
                    hybrid_manifest=root / "hybrid-serving/hybrid.manifest.json")
    return root, metadata, adapter


def test_generated_bundle_readiness_and_history_personalization(real_hybrid):
    root, metadata, engine = real_hybrid
    assert engine.readiness()["model_version"] == metadata["model_version"]
    assert engine.readiness()["retrieval_version"] == "hybrid-two-tower-rrf-local-v1"
    assert sha256_file(root / "hybrid-serving/two_tower_fold0.pt") == sha256_file(
        Path(__file__).resolve().parents[1] / "backend/artifacts/two_tower_fold0.pt")
    history = json.loads((Path(__file__).resolve().parents[1] / "docs/demos/hybrid/history.json").read_text())
    request = {"tripworld_region_id": "Q60", "dest_month": 6, "home_region_id": "Q84"}
    parks = engine.score({**request, "visited_place_ids": [p["id"] for p in history[:2]]})
    # Hold history length and source city constant; only places/interests differ.
    culture = engine.score({**request, "visited_place_ids": [p["id"] for p in history[2:4]]})
    assert len(parks.candidates) == len(culture.candidates) == 100
    park_ids = [p.place["id"] for p in parks.candidates]
    culture_ids = [p.place["id"] for p in culture.candidates]
    assert set(park_ids) != set(culture_ids), "Hybrid candidate membership should depend on history"
    assert park_ids[:10] != culture_ids[:10]
    assert parks.model_version == culture.model_version == metadata["model_version"]
    assert engine.score({**request, "visited_place_ids": [history[1]["id"], history[0]["id"], history[0]["id"]]}) == parks


def test_heldout_export_and_live_scores_match(real_hybrid):
    root, metadata, engine = real_hybrid
    predictions = pd.read_parquet(root / "hybrid-ranking-run/predictions.parquet")
    trips = pd.read_parquet(root / "gold/trips_multicity.parquet")
    selected = predictions.trip_id.drop_duplicates().sort_values().iloc[:5]
    for trip in trips[trips.trip_id.isin(selected)].itertuples(index=False):
        pool = engine.score({"tripworld_region_id": trip.dest_region_id,
                             "visited_place_ids": list(trip.history_pois),
                             "dest_month": int(trip.dest_month), "home_region_id": trip.home_region_id})
        expected = predictions[predictions.trip_id.eq(trip.trip_id)].set_index("poi_id").score
        assert set(expected.index) == {p.place["id"] for p in pool.candidates}
        for candidate in pool.candidates:
            assert candidate.raw_model_score == pytest.approx(expected[candidate.place["id"]], abs=1e-6)


def test_hybrid_http_accepts_context_and_rejects_missing_context(real_hybrid, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app
    root, metadata, _ = real_hybrid
    for key, value in {"TRIPWORLD_RANKER_RUN_DIR": root / "hybrid-ranking-run",
                       "TRIPWORLD_GOLD_DIR": root / "gold", "TRIPWORLD_PLACES_DB": root / "backend/places.sqlite",
                       "TRIPWORLD_HYBRID_MANIFEST": root / "hybrid-serving/hybrid.manifest.json"}.items():
        monkeypatch.setenv(key, str(value))
    history = json.loads((Path(__file__).resolve().parents[1] / "docs/demos/hybrid/history.json").read_text())
    request = {"tripworld_region_id": "Q60", "visited_place_ids": [p["id"] for p in history[:2]],
               "dest_month": 6, "home_region_id": "Q84"}
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        available, offset = set(), 0
        while True:
            homes = client.get("/home-regions/search", params={"limit": 100, "offset": offset})
            assert homes.status_code == 200, homes.text
            page = homes.json()
            available.update(row["id"] for row in page["items"])
            if page["next_offset"] is None:
                break
            offset = page["next_offset"]
        recorded_homes = set(pd.read_parquet(root / "gold/trips_multicity.parquet", columns=["home_region_id"]).home_region_id)
        assert recorded_homes <= available
        response = client.post("/recommendations", json=request)
        assert response.status_code == 200, response.text
        assert response.json()["model_version"] == metadata["model_version"]
        assert len(response.json()["results"]) == 10
        for field in ("dest_month", "home_region_id"):
            incomplete = dict(request)
            incomplete.pop(field)
            assert client.post("/recommendations", json=incomplete).status_code == 422
