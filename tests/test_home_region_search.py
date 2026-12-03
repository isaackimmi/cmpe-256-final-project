from backend.destination_catalog import Catalog
from backend_fixtures import FakeAdapter, mocked_model_client


def adapter():
    model = FakeAdapter()
    model.home_regions = (
        {"id": "Q84", "name": "Wrong duplicate label", "country": "United Kingdom"},
        {"id": "Qhome", "name": "Home Only City", "country": "United Kingdom"},
    )
    return model


def test_home_only_regions_are_searchable_without_becoming_destinations():
    with mocked_model_client(adapter()) as client:
        home = client.get("/home-regions/search", params={"q": "home only"})
        assert home.status_code == 200
        assert home.json()["items"] == [{"id": "Qhome", "name": "Home Only City", "country": "United Kingdom",
                                           "canonical_name": None, "canonical_metro_label": None, "matched_alias": None}]
        assert client.get("/destinations/search", params={"q": "home only"}).json()["items"] == []


def test_canonical_aliases_and_labels_are_preserved():
    with mocked_model_client(adapter()) as client:
        assert client.get("/home-regions/search", params={"q": "Kyoto"}).json() == client.get(
            "/destinations/search", params={"q": "Kyoto"}).json()
        london = client.get("/home-regions/search", params={"q": "London"}).json()["items"]
        assert next(region for region in london if region["id"] == "Q84")["name"] == "London"
        assert client.get("/home-regions/search", params={"q": "!!!"}).json()["items"] == []


def test_extra_home_pagination_has_no_duplicates_or_skips():
    with Catalog() as catalog:
        base_count = len(catalog.region_ids())
    with mocked_model_client(adapter()) as client:
        last_base = client.get("/home-regions/search", params={"limit": 1, "offset": base_count - 1}).json()
        assert last_base["next_offset"] == base_count
        extra = client.get("/home-regions/search", params={"limit": 1, "offset": base_count}).json()
        assert [row["id"] for row in extra["items"]] == ["Qhome"]
        assert extra["next_offset"] is None
        assert client.get("/home-regions/search", params={"limit": 101}).status_code == 422
