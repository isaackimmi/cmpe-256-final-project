"""Fabricated scores for the existing HTTP and signed-feedback contract tests."""

from contextlib import contextmanager
from types import MappingProxyType
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.catalog import places
from backend.main import app
from backend.services.recommendations import RecommendationService
from ml.ranking.online import ScoredCandidate, ScoredPool, UnsupportedDestination


class FakeAdapter:
    home_regions = ()
    def __init__(self, items=places):
        self.items = items

    def readiness(self):
        return {"model_version": "test-ranker-v1", "retrieval_version": "test-retrieval-v1",
                "supported_destinations": len({p.tripworld_region_id for p in self.items})}

    def score(self, request):
        region = request["tripworld_region_id"]
        visited = set(request["visited_place_ids"])
        if visited - {place.id for place in self.items}:
            raise ValueError("Unknown past place.")
        if region not in {place.tripworld_region_id for place in self.items}:
            raise UnsupportedDestination(region)
        return ScoredPool("test-ranker-v1", "test-retrieval-v1", tuple(
            ScoredCandidate(
                place=MappingProxyType(place.model_dump()), stage1_rank=rank + 1,
                stage1_score=1 / (rank + 1), raw_model_score=400 - 30 * rank,
                explanation="Test-only base explanation.",
            )
            for rank, place in enumerate(
                p for p in self.items if p.tripworld_region_id == region and p.id not in visited
            )
        ))


@contextmanager
def mocked_model_client(adapter=None):
    if adapter is None:
        adapter = FakeAdapter()
    with patch.object(RecommendationService, "from_environment",
                      side_effect=lambda ids: RecommendationService(ids, adapter)):
        with TestClient(app) as client:
            yield client
