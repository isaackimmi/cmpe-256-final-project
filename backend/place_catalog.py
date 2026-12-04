"""Build and query the past-place search catalog derived from cleaned TripWorld POIs."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unicodedata

from .install_model_bundle import ACTIVE
from .models import Place
from .schemas.search import SearchPage, SearchParams

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "data" / "gold" / "pois_clean.parquet"
DEFAULT_DATABASE = ROOT / "data" / "backend" / "places.sqlite"
logger = logging.getLogger(__name__)

ELIGIBLE_POIS_SQL = """
    SELECT poi_id, name, region_id, city_name, venue_schema, CAST(lon AS DOUBLE), CAST(lat AS DOUBLE)
    FROM read_parquet(?)
    WHERE is_recommendable = TRUE
        AND NULLIF(TRIM(poi_id), '') IS NOT NULL
        AND NULLIF(TRIM(name), '') IS NOT NULL
        AND NULLIF(TRIM(region_id), '') IS NOT NULL
        AND isfinite(lat) AND lat BETWEEN -90 AND 90
        AND isfinite(lon) AND lon BETWEEN -180 AND 180
"""


class CatalogUnavailable(RuntimeError):
    pass


def normalize(text: str) -> str:
    """Fold case/Latin accents while preserving other scripts and original names."""
    result = []
    latin = False
    for char in unicodedata.normalize("NFKD", text.casefold()):
        if char in "'’ʻ":
            continue
        if unicodedata.combining(char):
            if not latin:
                result.append(char)
        else:
            latin = "LATIN" in unicodedata.name(char, "")
            result.append(char)
    return " ".join("".join(result).split())


def database_path() -> Path:
    bundled = ACTIVE / "catalogs/places.sqlite"
    return Path(os.environ.get("TRIPWORLD_PLACES_DB") or (bundled if bundled.is_file() else DEFAULT_DATABASE)).resolve()


def search(params: SearchParams) -> SearchPage[Place]:
    """Read one page from the generated catalog; never fall back to demo records."""
    try:
        with closing(sqlite3.connect(database_path().as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute("""
                SELECT id, name, region_id AS tripworld_region_id, locality, category, lng, lat
                FROM places WHERE instr(search_name, ?) > 0
                ORDER BY sort_name, id LIMIT ? OFFSET ?
            """, (normalize(params.q), params.limit + 1, params.offset)).fetchall()
        items = [Place(**dict(row)) for row in rows[:params.limit]]
    except (sqlite3.Error, ValueError) as error:
        logger.warning("Past-place catalog unavailable at %s: %s", database_path(), error)
        raise CatalogUnavailable("Place search is temporarily unavailable.") from error
    return SearchPage(items=items, next_offset=params.offset + params.limit if len(rows) > params.limit else None)


def verify_source(source: Path) -> None:
    """Check that autocomplete was built from the serving bundle's cleaned POIs."""
    import duckdb

    database = database_path()
    try:
        with duckdb.connect() as raw, closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            model_rows = raw.execute(ELIGIBLE_POIS_SQL + " ORDER BY poi_id", [str(source)])
            search_rows = db.execute(
                "SELECT id, name, region_id, locality, category, lng, lat FROM places ORDER BY id"
            )
            while batch := model_rows.fetchmany(10_000):
                if batch != search_rows.fetchmany(10_000):
                    break
            else:
                if search_rows.fetchone() is None:
                    return
    except (sqlite3.Error, duckdb.Error) as error:
        raise CatalogUnavailable(f"Cannot verify past-place database {database} against {source}: {error}") from error
    raise CatalogUnavailable(
        f"Past-place database {database} differs from {source}. Build it from the matching cleaned POI snapshot."
    )


def build(source: Path = DEFAULT_SOURCE, output: Path = DEFAULT_DATABASE) -> dict:
    """Export eligible POIs atomically. DuckDB is needed only for this offline step."""
    import duckdb

    source, output = source.resolve(), output.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Cleaned POIs not found: {source}. Run python -m ml.data_pipeline first.")
    if source == output:
        raise ValueError("Source and output must be different files.")
    output.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    metadata = {"schema_version": 1, "source_sha256": digest.hexdigest(), "source": str(source)}
    with TemporaryDirectory(prefix="places-build-", dir=output.parent) as directory:
        temporary = Path(directory) / "places.sqlite"
        with duckdb.connect() as raw, closing(sqlite3.connect(temporary)) as db:
            db.executescript("""
                CREATE TABLE places (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, region_id TEXT NOT NULL,
                    locality TEXT, category TEXT, lng REAL NOT NULL, lat REAL NOT NULL,
                    search_name TEXT NOT NULL, sort_name TEXT NOT NULL
                );
                CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            cursor = raw.execute(ELIGIBLE_POIS_SQL, [str(source)])
            count = 0
            while batch := cursor.fetchmany(10_000):
                db.executemany("INSERT INTO places VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                    (*row, normalize(row[1]), row[1].casefold()) for row in batch
                ])
                count += len(batch)
            if not count:
                raise ValueError("No eligible named POIs with valid coordinates; catalog was not replaced.")
            metadata["rows"] = count
            db.execute("CREATE INDEX places_order ON places(sort_name, id)")
            db.executemany("INSERT INTO metadata VALUES (?, ?)", [
                (key, json.dumps(value)) for key, value in metadata.items()
            ])
            db.commit()
        temporary.replace(output)
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build"])
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), indent=2))


if __name__ == "__main__":
    main()
