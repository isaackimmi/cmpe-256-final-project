"""Build the destination FTS/paging indexes without changing catalog labels."""
from __future__ import annotations

import sqlite3


def build_index(con: sqlite3.Connection) -> None:
    # Existing FTS5 prefix searches are already sub-millisecond locally. Keep
    # their tokenizer/index intact; only blank browsing needed a covering index.
    con.executescript("""
        CREATE INDEX IF NOT EXISTS destinations_browse
            ON destinations(normalized_name, country_name, region_id);
        INSERT OR REPLACE INTO build_metadata VALUES ('search_index_version', '2');
        INSERT INTO destination_search(destination_search, rank) VALUES ('integrity-check', 1);
    """)
    con.commit()
