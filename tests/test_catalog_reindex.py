"""Operator migrations preserve the input and replace output only on success."""
import sqlite3
from unittest.mock import patch

import pytest

from backend.index_catalogs import reindex
from backend.place_search_index import query


def test_operator_migration_preserves_source_and_produces_searchable_output(tmp_path):
    source, output = tmp_path / 'old.sqlite', tmp_path / 'indexed.sqlite'
    with sqlite3.connect(source) as db:
        db.executescript('''
            CREATE TABLE places(id TEXT, name TEXT, region_id TEXT, locality TEXT,
                category TEXT, lng REAL, lat REAL, search_name TEXT, sort_name TEXT);
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
            INSERT INTO places VALUES ('cafe', 'A Cafe', 'city', NULL, NULL,
                1, 2, 'a cafe', 'a cafe');
        ''')
    original = source.read_bytes()
    assert reindex('places', source, output) == output
    assert source.read_bytes() == original
    sql, args = query('cafe')
    with sqlite3.connect(output) as db:
        assert db.execute(sql, (*args, 21, 0)).fetchone()[0] == 'cafe'
    prior_output = output.read_bytes()
    with patch('backend.index_catalogs.index_places', side_effect=ValueError('Index failed')):
        with pytest.raises(ValueError, match='Index failed'):
            reindex('places', source, output)
    assert output.read_bytes() == prior_output
    assert not list(tmp_path.glob('catalog-index-*'))
