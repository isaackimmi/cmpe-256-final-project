"""Destination reindexing retains alias/ranking behavior and indexed browsing."""
import sqlite3
import shutil

from backend.destination_catalog import Catalog, DEFAULT_DATABASE
from backend.destination_search_index import build_index


def test_reindex_preserves_destinations_and_query_results(tmp_path):
    baseline = tmp_path / 'before.sqlite'
    indexed = tmp_path / 'after.sqlite'
    shutil.copyfile(DEFAULT_DATABASE, baseline)
    shutil.copyfile(DEFAULT_DATABASE, indexed)
    with sqlite3.connect(baseline) as db:
        db.executescript('''DROP TABLE destination_search;
            CREATE VIRTUAL TABLE destination_search USING fts5(normalized_name, normalized_country,
            content='destination_aliases',content_rowid='id',
            tokenize='unicode61 remove_diacritics 0',prefix='2 3 4');
            INSERT INTO destination_search(destination_search) VALUES ('rebuild');''')
    with sqlite3.connect(indexed) as db:
        build_index(db)
        definition = db.execute("SELECT sql FROM sqlite_master WHERE name='destination_search'").fetchone()[0]
        assert "prefix='2 3 4'" in definition
        plan = db.execute('''EXPLAIN QUERY PLAN SELECT region_id FROM destinations
            ORDER BY normalized_name,country_name,region_id LIMIT 21''').fetchall()
        assert any('destinations_browse' in row[3] for row in plan)
        assert not any('TEMP B-TREE' in row[3] for row in plan)
    with Catalog(baseline) as before, Catalog(indexed) as after:
        for query in ('', 'L', 'Lo', 'London United Kingdom', 'Kyoto', 'Kyo', 'Sao Paulo', '東京', 'กรุงเทพ', 'zzzznone', '" OR 1=1 --'):
            for offset in (0, 3, 20):
                assert before.search_page(query, limit=3, offset=offset) == after.search_page(query, limit=3, offset=offset)
