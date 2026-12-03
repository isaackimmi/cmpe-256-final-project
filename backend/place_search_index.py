"""Offline, deterministic indexes for literal substring autocomplete.

Alphabetical document ranks let SQLite stream matches in API order without
sorting the entire matching set. Trigram postings have no positions: intersect
literal 3-character grams, then check instr() on the much smaller candidate set.
Short grams retain the existing one/two-character (including CJK) semantics.
"""
from __future__ import annotations

import json
import sqlite3

INDEX_VERSION = 2


def build_index(con: sqlite3.Connection) -> None:
    """Build only in a private, unpublished database; callers replace atomically."""
    con.executescript("""
        DROP TABLE IF EXISTS place_search;
        DROP TABLE IF EXISTS place_shortgrams;
        DROP TABLE IF EXISTS place_search_documents;
        CREATE TABLE place_search_documents (
            rank INTEGER PRIMARY KEY, place_rowid INTEGER NOT NULL UNIQUE,
            search_name TEXT NOT NULL
        );
        INSERT INTO place_search_documents(place_rowid, search_name)
            SELECT rowid, search_name FROM places ORDER BY sort_name, id;
        CREATE VIRTUAL TABLE place_search USING fts5(
            search_name, content='place_search_documents', content_rowid='rank',
            tokenize='trigram case_sensitive 1', detail=none
        );
        INSERT INTO place_search(place_search) VALUES ('rebuild');
        CREATE TABLE place_shortgrams (
            gram TEXT NOT NULL, rank INTEGER NOT NULL,
            PRIMARY KEY(gram, rank)
        ) WITHOUT ROWID;
    """)
    cursor = con.execute('SELECT rank, search_name FROM place_search_documents')
    while batch := cursor.fetchmany(2000):
        con.executemany('INSERT INTO place_shortgrams VALUES (?, ?)', (
            (gram, rank)
            for rank, name in batch
            for gram in sorted(set(name) | {name[i:i+2] for i in range(len(name)-1)})
        ))
    con.execute('INSERT OR REPLACE INTO metadata VALUES (?, ?)',
                ('search_index_version', json.dumps(INDEX_VERSION)))
    con.execute("INSERT INTO place_search(place_search) VALUES ('optimize')")
    validate_index(con)
    con.commit()


def validate_index(con: sqlite3.Connection) -> None:
    """Validate schema and external-content FTS consistency before installation."""
    version = con.execute("SELECT value FROM metadata WHERE key='search_index_version'").fetchone()
    if not version or json.loads(version[0]) != INDEX_VERSION:
        raise ValueError('Place search indexes are missing or outdated; run backend.install_place_catalog.')
    count, documents = con.execute('''
        SELECT (SELECT count(*) FROM places),
               (SELECT count(*) FROM place_search_documents)
    ''').fetchone()
    if count != documents:
        raise ValueError('Place search document count mismatch')
    con.execute("INSERT INTO place_search(place_search, rank) VALUES ('integrity-check', 1)")


def query(term: str) -> tuple[str, tuple]:
    columns = 'p.id, p.name, p.region_id AS tripworld_region_id, p.locality, p.category, p.lng, p.lat'
    if not term:
        return (f'''SELECT {columns} FROM place_search_documents d
                    JOIN places p ON p.rowid=d.place_rowid
                    ORDER BY d.rank LIMIT ? OFFSET ?''', ())
    if len(term) < 3 or "\x00" in term:
        return (f'''SELECT {columns} FROM place_shortgrams g
                    JOIN place_search_documents d ON d.rank=g.rank
                    JOIN places p ON p.rowid=d.place_rowid
                    WHERE g.gram=? AND instr(d.search_name, ?) > 0
                    ORDER BY g.rank LIMIT ? OFFSET ?''', (term[:2], term))
    # Each quoted token is exactly three Unicode characters. Never pass user FTS
    # syntax through, and do not use phrase positions with detail=none indexes.
    grams = sorted({term[i:i+3] for i in range(len(term)-2)})
    match = ' AND '.join('"' + gram.replace('"', '""') + '"' for gram in grams)
    return (f'''SELECT {columns} FROM place_search f
                JOIN place_search_documents d ON d.rank=f.rowid
                JOIN places p ON p.rowid=d.place_rowid
                WHERE place_search MATCH ? AND instr(d.search_name, ?) > 0
                ORDER BY f.rowid LIMIT ? OFFSET ?''', (match, term))
