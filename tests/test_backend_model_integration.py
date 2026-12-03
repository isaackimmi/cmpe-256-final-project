"""Exercise serving over HTTP with the validated real artifacts when configured."""

from collections import Counter
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.main import app
from backend.schemas.recommendations import RecommendationRequest
from ml.ranking.online import OnlineRecommender
from ml.serving_assets import sha256_file


PARKS = ["foursquare:4d52bfb4e02754813108b8b6", "foursquare:4b7ffcd1f964a520e94830e3",
         "foursquare:4ac518cdf964a520f2a520e3"]
CULTURE = ["foursquare:4ae2d9f8f964a5208d8f21e3", "foursquare:4ac518d2f964a5203da720e3",
           "foursquare:4ac518cdf964a520e6a520e3"]
KYOTO = {"tripworld_region_id": "Q35765", "visited_place_ids": PARKS[:2]}
VERSION = "lgbm_planner_popularity_diagnostic_v1"


@pytest.fixture(scope="module")
def real_client():
    variables = ("TRIPWORLD_TEST_GOLD", "TRIPWORLD_TEST_RANKER", "TRIPWORLD_TEST_PLACES_DB")
    if not os.environ.get(variables[2]):
        pytest.skip(f"Set {', '.join(variables)} to run the real backend probe.")
    assert all(os.environ.get(name) for name in variables)
    settings = {
        "TRIPWORLD_GOLD_DIR": os.environ[variables[0]],
        "TRIPWORLD_RANKER_RUN_DIR": os.environ[variables[1]],
        "TRIPWORLD_PLACES_DB": os.environ[variables[2]],
        "TRIPWORLD_HYBRID_MANIFEST": "",
        "ITINERARY_SIGNING_KEY": "test-only-signing-key-with-more-than-32-bytes",
    }
    with patch.dict(os.environ, settings), ExitStack() as stack:
        with patch.object(OnlineRecommender, "from_bundle", wraps=OnlineRecommender.from_bundle) as loader:
            client = stack.enter_context(TestClient(app))
            assert client.app_state["recommendation_service"].adapter is not None
            assert client.post("/recommendations", json=KYOTO).status_code == 200
            assert client.post("/recommendations", json=KYOTO).status_code == 200
            loader.assert_called_once()
        yield client


def post(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def bounds_at(place):
    return {"west": place["lng"], "east": place["lng"], "south": place["lat"], "north": place["lat"]}


def test_real_catalog_ids_hydrate_and_retain_the_pool_for_bounds(real_client):
    destination = real_client.get("/destinations/search", params={"q": "Kyoto"}).json()["items"][0]
    assert destination["id"] == KYOTO["tripworld_region_id"] and destination["canonical_name"] == "Osaka"
    for name, poi_id in zip(("Gunnersbury Park", "Kensington Gardens"), PARKS[:2], strict=True):
        hits = real_client.get("/places/search", params={"q": name}).json()["items"]
        assert any(p["id"] == poi_id and p["tripworld_region_id"] == "Q84" for p in hits)

    data = post(real_client, "/recommendations", KYOTO)
    assert data["model_version"] == VERSION
    assert [p["rank"] for p in data["results"]] == list(range(1, 11))
    first = data["results"][0]
    fields = {"id", "name", "tripworld_region_id", "locality", "category", "lng", "lat", "rank", "explanation"}
    assert all(set(p) == fields and p["explanation"] for p in data["results"])
    hits = real_client.get("/places/search", params={"q": first["name"]}).json()["items"]
    match = next(p for p in hits if p["id"] == first["id"])
    for field in ("name", "locality", "tripworld_region_id", "lat", "lng"):
        assert first[field] == match[field]
    assert first["category"] == "Performing Arts Theater" and match["category"] == "schema:PerformingArtsTheater"

    service = real_client.app_state["recommendation_service"]
    pool = service.get_candidates(RecommendationRequest(**KYOTO))
    assert pool.retrieval_version == "stage1-popularity-score"
    assert len(pool.candidates) == 100 and {p.stage1_rank for p in pool.candidates} == set(range(1, 101))
    assert all(math.isfinite(p.raw_model_score) and p.place["tripworld_region_id"] == destination["id"]
               for p in pool.candidates)
    first_ten = {p["id"] for p in data["results"]}
    first_ten_coords = {tuple(bounds_at(p).values()) for p in data["results"]}
    outside = next(p.place for p in pool.candidates[10:] if tuple(bounds_at(p.place).values()) not in first_ten_coords)
    narrow = post(real_client, "/recommendations", {**KYOTO, "bounds": bounds_at(outside)})
    assert narrow == pool.select(bounds_at(outside))
    assert outside["id"] in {p["id"] for p in narrow["results"]} - first_ten

    visited = {**KYOTO, "visited_place_ids": [*KYOTO["visited_place_ids"], first["id"]]}
    refill = service.get_candidates(RecommendationRequest(**visited))
    assert len(refill.candidates) == 100 and first["id"] not in {p.place["id"] for p in refill.candidates}
    cold = post(real_client, "/recommendations", {**KYOTO, "visited_place_ids": [first["id"]]})
    assert cold["model_version"] == "stage1-popularity-score"


def test_real_personalization_and_request_isolation(real_client):
    parks = {"tripworld_region_id": "Q60", "visited_place_ids": PARKS}
    culture = {**parks, "visited_place_ids": CULTURE}
    park_results = post(real_client, "/recommendations", parks)
    culture_results = post(real_client, "/recommendations", culture)
    assert park_results["model_version"] == culture_results["model_version"] == VERSION
    assert park_results["results"][0]["name"] == "Central Park"
    assert culture_results["results"][0]["name"] == "The Metropolitan Museum of Art"
    assert post(real_client, "/recommendations", {**parks, "visited_place_ids": [*reversed(PARKS), PARKS[0]]}) == park_results
    legacy = {"destination_region_id": parks["tripworld_region_id"], "visited_place_ids": PARKS}
    assert post(real_client, "/recommendations", legacy) == park_results
    for ids in ([], ["a1-mamas"], ["missing"]):
        assert real_client.post("/recommendations", json={**parks, "visited_place_ids": ids}).status_code == 422


def test_real_model_feedback_through_mocked_gemini_http(real_client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-provider-key")
    scope = {**KYOTO, "session_id": "real-asset-integration"}
    calls = []

    async def gemini_post(_client, url, **kwargs):
        prompt = kwargs["json"]["contents"][0]["parts"][0]["text"]
        received = json.loads(prompt.split("\n", 1)[1])
        calls.append(received)
        by_category = Counter()
        for entry in received:
            by_category[entry["category"]] += 1 if entry["vote"] == "like" else -1
        weights = [{"category": category, "weight": max(-1, min(1, total))}
                   for category, total in by_category.items()]
        return httpx.Response(
            200, request=httpx.Request("POST", url),
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(weights)}]}}]},
        )

    monkeypatch.setattr("backend.services.agent.httpx.AsyncClient.post", gemini_post)
    base = post(real_client, "/recommendations", scope)
    disliked, liked, other = base["results"][:3]
    narrow = {**scope, "bounds": bounds_at(other)}
    current = post(real_client, "/recommendations", narrow)
    assert not calls
    votes = [{"place_id": disliked["id"], "vote": "dislike"}, {"place_id": liked["id"], "vote": "like"}]
    payload = {**narrow, "current_place_ids": [p["id"] for p in current["results"]], "feedback": votes}
    assert {v["place_id"] for v in votes}.isdisjoint(payload["current_place_ids"])
    feedback = post(real_client, "/agent/feedback", payload)
    assert len(calls) == 1
    assert calls[0] == [
        {"place": p["name"], "category": p["category"], "vote": v["vote"]}
        for p, v in zip((disliked, liked), votes, strict=True)
    ]
    assert feedback["model_version"] == VERSION
    assert feedback["results"] == current["results"]
    accepted = {**scope, "accepted_context": feedback["accepted_context"]}
    adjusted = post(real_client, "/recommendations", accepted)
    assert adjusted["results"][1]["id"] == liked["id"]
    assert disliked["id"] not in {p["id"] for p in adjusted["results"]}
    assert len(adjusted["results"]) == 10
    assert post(real_client, "/recommendations", {**accepted, "bounds": bounds_at(other)})["results"] == current["results"]
    assert post(real_client, "/recommendations", accepted) == adjusted
    assert post(real_client, "/recommendations", scope) == base
    post(real_client, "/agent/feedback", {**payload, "accepted_context": accepted["accepted_context"]})
    assert len(calls) == 1


@pytest.mark.parametrize("problem", ["unconfigured", "missing", "legacy", "planner-inputs", "search-snapshot"])
def test_startup_model_errors_are_visible_without_fixtures(problem, tmp_path, monkeypatch, caplog):
    run_dir = tmp_path / "run"
    monkeypatch.setenv("TRIPWORLD_RANKER_RUN_DIR", str(run_dir))
    monkeypatch.setenv("TRIPWORLD_GOLD_DIR", str(tmp_path / "gold"))
    monkeypatch.delenv("TRIPWORLD_HYBRID_MANIFEST", raising=False)
    expected = "Cannot read serving manifest"
    if problem == "unconfigured":
        monkeypatch.delenv("TRIPWORLD_RANKER_RUN_DIR")
        expected = "require TRIPWORLD_RANKER_RUN_DIR"
    elif problem == "legacy":
        old = Path(__file__).resolve().parents[1] / "backend/artifacts/lgbm_locality_v1_fold0.joblib"
        run_dir.mkdir()
        (run_dir / "ranker.joblib").symlink_to(old)
        (run_dir / "manifest.json").write_text(json.dumps({"outputs": {"ranker.joblib": sha256_file(old)}}))
        expected = "Stage 2"
    elif problem in ("planner-inputs", "search-snapshot"):
        from types import SimpleNamespace

        required = ("dest_month", "home_region_id") if problem == "planner-inputs" else ()
        monkeypatch.setattr(OnlineRecommender, "from_bundle",
                            lambda *args, **kwargs: SimpleNamespace(required_warm_request_fields=required))
        if required:
            expected = "fields the planner does not collect: dest_month, home_region_id"
        else:
            monkeypatch.setenv("TRIPWORLD_PLACES_DB", str(tmp_path / "missing.sqlite"))
            expected = "Cannot verify past-place database"

    with patch("backend.services.agent.interpret") as provider, TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/destinations/search", params={"q": "Kyoto"}).json()["items"][0]["id"] == "Q35765"
        assert client.post("/recommendations", json=KYOTO).status_code == 503
        feedback = {**KYOTO, "session_id": "unavailable-model", "current_place_ids": [], "feedback": []}
        assert client.post("/agent/feedback", json=feedback).status_code == 503
        provider.assert_not_called()
    assert expected in caplog.text
