"""Month/home context reaches inference and remains bound to accepted feedback."""

import pytest

from backend_fixtures import FakeAdapter, mocked_model_client


BASE = {"tripworld_region_id": "Q35765", "visited_place_ids": ["a1-mamas"]}


@pytest.mark.parametrize("month", [0, 13, True, 6.5, "6"])
def test_invalid_month_is_rejected_before_scoring(month):
    with mocked_model_client() as client:
        response = client.post("/recommendations", json={**BASE, "dest_month": month})
        assert response.status_code == 422


def test_explicit_context_reaches_the_existing_model_unchanged():
    class Capture(FakeAdapter):
        def score(self, request):
            self.request = request
            return super().score(request)

    adapter = Capture()
    with mocked_model_client(adapter) as client:
        response = client.post("/recommendations", json={**BASE, "dest_month": 12, "home_region_id": "Q84"})
        assert response.status_code == 200
        assert adapter.request["dest_month"] == 12
        assert adapter.request["home_region_id"] == "Q84"


def test_feedback_context_cannot_be_reused_after_month_or_home_changes(monkeypatch):
    monkeypatch.setenv("ITINERARY_SIGNING_KEY", "local-test-only-hybrid-contract-key-32")
    scope = {**BASE, "dest_month": 6, "home_region_id": "Q84", "session_id": "hybrid-scope"}
    with mocked_model_client() as client:
        initial = client.post("/recommendations", json=scope).json()
        generated = client.post("/agent/feedback", json={**scope, "current_place_ids": [p["id"] for p in initial["results"]], "feedback": []})
        assert generated.status_code == 200
        accepted = {**scope, "accepted_context": generated.json()["accepted_context"]}
        assert client.post("/recommendations", json=accepted).status_code == 200
        for change in ({"dest_month": 7}, {"home_region_id": "Q90"}, {"dest_month": None}):
            assert client.post("/recommendations", json={**accepted, **change}).status_code == 409
