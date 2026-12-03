"""Literal-result equivalence and query-plan regressions for indexed search."""
import random
import sqlite3

import pytest

from backend.place_catalog import normalize
from backend.place_search_index import build_index, query, validate_index


@pytest.fixture
def database():
    con = sqlite3.connect(':memory:')
    con.executescript('''
        CREATE TABLE places(id TEXT PRIMARY KEY, name TEXT, region_id TEXT,
            locality TEXT, category TEXT, lng REAL, lat REAL, search_name TEXT, sort_name TEXT);
        CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
    ''')
    names = ['Alpha Cafe', 'Alpha Cafe', 'Café d’Orsay', '東京美術館',
             'กรุงเทพมหานคร', '100%_Cafe', '"a"b"c', 'Fish House', 'aaabbbccc',
             'aaxbbxcc', '👩🏽 Café', 'אבגד', '한글 박물관', 'A\x00B café']
    for i, name in enumerate(names):
        con.execute('INSERT INTO places VALUES (?,?,?,?,?,?,?,?,?)',
                    (str(i), name, 'region', None, None, 0, 0, normalize(name), name.casefold()))
    build_index(con)
    yield con, names
    con.close()


def reference(con, term, limit, offset):
    return con.execute('''SELECT id,name,region_id,locality,category,lng,lat FROM places
        WHERE instr(search_name,?)>0 ORDER BY sort_name,id LIMIT ? OFFSET ?''',
        (term, limit, offset)).fetchall()


def test_index_matches_literal_scan_across_scripts_and_pages(database):
    con, names = database
    terms = {'', '%', '_', 'not a real place', '" OR 1=1 --', 'NEAR(cafe)',
             'aaabbbccc', 'a\x00b', '\x00', '\x00b'}
    rng = random.Random(256)
    for name in names:
        normalized = normalize(name)
        terms.update(normalized[i:i+n] for i in range(len(normalized)) for n in (1, 2, 3, 5))
        for _ in range(8):
            terms.add(''.join(rng.choices(normalized, k=4)))
    for term in terms:
        statement, args = query(term)
        for limit, offset in [(3, 0), (2, 1), (4, 5)]:
            assert con.execute(statement, (*args, limit, offset)).fetchall() == reference(con, term, limit, offset), repr(term)


def test_query_plans_use_search_postings_without_full_place_scan_or_sort(database):
    con, _ = database
    for term in ('coffee', 'gold course', '東京', '東', '%'):
        sql, args = query(term)
        plan = ' '.join(row[3] for row in con.execute('EXPLAIN QUERY PLAN ' + sql, (*args, 21, 0)))
        assert 'SCAN p' not in plan
        assert 'TEMP B-TREE' not in plan
        assert ('VIRTUAL TABLE INDEX' if len(term) >= 3 else 'gram=?') in plan


def test_integrity_validation_rejects_incomplete_document_mapping(database):
    con, _ = database
    con.execute('DELETE FROM place_search_documents WHERE rank=1')
    with pytest.raises(ValueError, match='count mismatch'):
        validate_index(con)
