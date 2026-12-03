from backend.models import Place
from backend.schemas.recommendations import RecommendationRequest
from backend.services.accepted_context import AcceptedContext, pool_digest
from backend.services.recommendations import build_recommendations, rank_candidates
from backend_fixtures import FakeAdapter, mocked_model_client


def test_existing_http_shape_uses_adapter_fields():
    request = RecommendationRequest(tripworld_region_id="Q35765", visited_place_ids=["a1-mamas"])
    with mocked_model_client() as client:
        service = client.app_state["recommendation_service"]
        pool = service.get_candidates(request)
        response = client.post("/recommendations", json=request.model_dump())
        assert response.status_code == 200
        assert response.json() == pool.select()
        assert response.json()["model_version"] == "test-ranker-v1"
    from ml.serving_assets import ArtifactError
    broken = FakeAdapter()
    broken.readiness = lambda: (_ for _ in ()).throw(ArtifactError("Invalid prediction"))
    with mocked_model_client(broken) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        assert [p["rank"] for p in response.json()["results"]] == [1, 2, 3, 4]
        assert all(p["explanation"] == "Test-only base explanation." for p in response.json()["results"])


def test_unknown_ids_keep_existing_errors():
    with mocked_model_client() as client:
        for region, visited, detail in [
            ("missing", ["a1-mamas"], "Unknown destination"),
            ("Q35765", ["missing"], "Unknown past place."),
        ]:
            response = client.post("/recommendations", json={"tripworld_region_id": region, "visited_place_ids": visited})
            assert response.status_code == 422
            assert response.json()["detail"] == detail


def test_adjust_full_pool_in_model_score_units_before_viewport_and_limit():
    places = [Place(id=f"p{i}", name=f"Place {i}", tripworld_region_id="Q35765", lat=35, lng=135 + i * .001,
                    category="Preferred" if i in (4, 5, 12) else "Other") for i in range(16)]
    request = RecommendationRequest(
        tripworld_region_id="Q35765", visited_place_ids=["p15"],
        bounds={"west": 135.0119, "east": 135.0121, "south": 35, "north": 35},
    )
    with mocked_model_client(FakeAdapter(places)) as client:
        service = client.app_state["recommendation_service"]
        pool = service.get_candidates(request)
        scores = [p.raw_model_score for p in pool.candidates]
        assert len(pool.candidates) == 15
        assert len(pool.select()["results"]) == 10
        assert scores[:2] == [400, 370]
        assert "p12" not in {p["id"] for p in pool.select()["results"]}

        accepted = AcceptedContext(
            version=2, source_version=pool.model_version, pool_digest=pool_digest(pool),
            session_id="s", tripworld_region_id="Q35765", visited_place_ids=["p15"], expires_at=1,
            votes={"p0": "dislike", "p5": "like"}, weights={"Other": 0, "Preferred": 1}, liked_positions={"p5": 3},
        )
        adjusted = rank_candidates(pool, accepted)
        assert adjusted[:6] == ["p1", "p2", "p4", "p5", "p3", "p6"]
        assert "p0" not in adjusted and "p15" not in adjusted
        assert [p.id for p in build_recommendations(pool, request, accepted).results] == ["p12"]
        assert [p.raw_model_score for p in pool.candidates] == scores

        # Changing score units must not change feedback's meaning. An arbitrary
        # offset in raw units would give a different order after rescaling.
        from dataclasses import replace
        scaled = replace(pool, candidates=tuple(replace(p, raw_model_score=1000 * p.raw_model_score + 70)
                                                for p in pool.candidates))
        assert rank_candidates(scaled, accepted) == adjusted


def test_model_readiness_is_separate_from_liveness():
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.services.recommendations import RecommendationService

    with patch.object(RecommendationService, "from_environment", side_effect=lambda ids: RecommendationService(ids, None)):
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/ready").status_code == 503
    with mocked_model_client() as client:
        response = client.get("/ready")
        assert response.status_code == 200
        assert response.json()["model_version"] == "test-ranker-v1"


def test_history_request_size_is_bounded_before_scoring():
    with mocked_model_client() as client:
        for ids in [["a1-mamas"] * 501, ["x" * 257]]:
            assert client.post("/recommendations", json={"tripworld_region_id": "Q35765", "visited_place_ids": ids}).status_code == 422
