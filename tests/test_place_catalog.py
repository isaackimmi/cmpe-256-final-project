"""Past-place API tests use tiny catalogs; no local dataset/download is required."""
from pathlib import Path
import sqlite3

import duckdb
from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.place_catalog import CatalogUnavailable, build, verify_source


def write_source(path: Path, duplicate=False):
    with duckdb.connect() as con:
        con.execute("""
            CREATE TABLE source AS
            SELECT * FROM (VALUES
                ('p-cafe','Café d’Orsay','Q90','Paris','schema:CafeOrCoffeeShop',2.3,48.8,TRUE),
                ('p-museum','東京美術館','Q1490','Tokyo','schema:Museum',139.7,35.6,TRUE),
                ('p-alpha-2','Alpha Park','Q84','London','schema:Park',-0.1,51.5,TRUE),
                ('p-alpha-1','Alpha Park','Q84','London','schema:Park',-0.2,51.5,TRUE),
                ('p-percent','100% Cafe','Q90','Paris','schema:CafeOrCoffeeShop',2.3,48.8,TRUE),
                ('p-closed','Closed Place','Q90','Paris','schema:Museum',2.3,48.8,FALSE),
                ('p-missing','Missing GPS','Q90','Paris','schema:Museum',NULL,48.8,TRUE),
                ('p-invalid','Invalid GPS','Q90','Paris','schema:Museum',181.0,48.8,TRUE)
            ) AS p(poi_id,name,region_id,city_name,venue_schema,lon,lat,is_recommendable)
        """)
        if duplicate:
            con.execute("INSERT INTO source SELECT * FROM source WHERE poi_id='p-cafe'")
        escaped = str(path).replace("'", "''")
        con.execute(f"COPY source TO '{escaped}' (FORMAT PARQUET)")


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    source = tmp_path / "cleaned pois.parquet"
    output = tmp_path / "places.sqlite"
    write_source(source)
    metadata = build(source, output)
    monkeypatch.setenv('TRIPWORLD_PLACES_DB', str(output))
    return source, output, metadata


def test_build_preserves_real_ids_and_filters_ineligible_places(catalog):
    _, output, metadata = catalog
    assert metadata['rows'] == 5
    with sqlite3.connect(output) as con:
        assert con.execute('SELECT id FROM places ORDER BY id').fetchall() == [
            ('p-alpha-1',), ('p-alpha-2',), ('p-cafe',), ('p-museum',), ('p-percent',)]
        assert con.execute("SELECT name,region_id,category FROM places WHERE id='p-museum'").fetchone() == (
            '東京美術館', 'Q1490', 'schema:Museum')


def test_serving_snapshot_check_rejects_a_mismatched_search_catalog(catalog):
    source, output, _ = catalog
    verify_source(source)
    with sqlite3.connect(output) as con:
        con.execute("UPDATE places SET region_id='Q84' WHERE id='p-museum'")
    with pytest.raises(CatalogUnavailable, match="differs from"):
        verify_source(source)


@pytest.mark.parametrize('query,expected', [
    ('CAFE DORSAY', ['p-cafe']), ('東京', ['p-museum']),
    ('Alpha', ['p-alpha-1','p-alpha-2']), ('%', ['p-percent']),
    ('not a real place', []), ("' OR 1=1 --", []),
])
def test_search_uses_clean_catalog_with_literal_normalized_queries(catalog, query, expected):
    with TestClient(app) as client:
        response = client.get('/places/search', params={'q':query})
    assert response.status_code == 200
    assert [p['id'] for p in response.json()['items']] == expected
    assert response.json()['next_offset'] is None
    if expected == ['p-cafe']:
        assert response.json()['items'][0] == {
            'id':'p-cafe', 'name':'Café d’Orsay', 'tripworld_region_id':'Q90',
            'locality':'Paris', 'category':'schema:CafeOrCoffeeShop', 'lng':2.3, 'lat':48.8}


def test_pagination_is_stable_and_last_page_is_terminal(catalog):
    with TestClient(app) as client:
        whole = client.get('/places/search', params={'limit':100}).json()
        items, offset = [], 0
        while True:
            page = client.get('/places/search', params={'limit':2,'offset':offset}).json()
            items.extend(page['items'])
            if page['next_offset'] is None:
                break
            offset = page['next_offset']
        assert items == whole['items']
        assert len({p['id'] for p in items}) == 5
        assert client.get('/places/search',params={'offset':5}).json() == {'items':[], 'next_offset':None}
        last = client.get('/places/search',params={'limit':1,'offset':4}).json()
        assert last['items'] == whole['items'][-1:] and last['next_offset'] is None


@pytest.mark.parametrize('problem',['missing','corrupt'])
def test_unavailable_catalog_returns_503_not_demo_data(tmp_path, monkeypatch, problem):
    path=tmp_path/'unavailable.sqlite'
    if problem=='corrupt':
        path.write_text('not a database')
    monkeypatch.setenv('TRIPWORLD_PLACES_DB',str(path))
    with TestClient(app) as client:
        response=client.get('/places/search',params={'q':'Kyoto'})
        assert response.status_code==503
        assert response.json()=={'detail':'Place search is temporarily unavailable.'}
        # Destination search remains independent from the real POI catalog.
        assert client.get('/destinations/search').status_code==200


def test_failed_rebuild_keeps_previous_catalog(catalog):
    source, output, _ = catalog
    before = output.read_bytes()
    write_source(source,duplicate=True)
    with pytest.raises(sqlite3.IntegrityError):
        build(source,output)
    assert output.read_bytes()==before


def test_missing_source_does_not_create_catalog(tmp_path):
    with pytest.raises(FileNotFoundError,match='Cleaned POIs not found'):
        build(tmp_path/'missing.parquet',tmp_path/'places.sqlite')
    assert not (tmp_path/'places.sqlite').exists()


def test_request_limits_are_validated(catalog):
    with TestClient(app) as client:
        for params in [{'limit':0},{'limit':101},{'offset':-1},{'q':'a'*201}]:
            assert client.get('/places/search',params=params).status_code==422
