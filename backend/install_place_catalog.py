"""Install the versioned past-place database for local development and Render.

The checked-in manifest pins the download and database checksums. No cleaning or
ML dependencies are needed: FTS5 indexes are built after source verification.
Existing custom
catalogs selected through TRIPWORLD_PLACES_DB are left under the operator's control.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from .place_catalog import DEFAULT_DATABASE
from .place_search_index import INDEX_VERSION, build_index

MANIFEST = Path(__file__).parent / "artifacts" / "places.manifest.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def index_is_current(path: Path, source_sha256: str | None = None) -> bool:
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as database:
            metadata = dict(database.execute("SELECT key, value FROM metadata"))
            if json.loads(metadata.get("search_index_version", "null")) != INDEX_VERSION:
                return False
            if source_sha256 and json.loads(metadata.get("installed_source_sha256", "null")) != source_sha256:
                return False
            database.execute("SELECT rowid FROM place_search WHERE place_search MATCH ? LIMIT 1",
                             ('"fts"',)).fetchall()
            database.execute("SELECT rank FROM place_shortgrams WHERE gram=? LIMIT 1", ("x",)).fetchall()
            return database.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except (sqlite3.Error, ValueError, TypeError):
        return False


def install(manifest_path: Path = MANIFEST, output: Path | None = None) -> Path:
    metadata = json.loads(manifest_path.read_text())
    custom = os.environ.get("TRIPWORLD_PLACES_DB") if output is None else None
    target = (output or (Path(custom) if custom else DEFAULT_DATABASE)).resolve()
    if metadata.get("search_index_version") not in (None, INDEX_VERSION):
        raise ValueError("Unsupported place search index version in manifest")
    indexed = metadata.get("search_index_version") == INDEX_VERSION
    if custom:
        if not target.is_file():
            raise FileNotFoundError(f"Custom TRIPWORLD_PLACES_DB does not exist: {target}")
        if indexed and not index_is_current(target):
            raise ValueError("Custom place catalog needs indexes. Use python -m backend.index_catalogs places --source <catalog> --output <indexed-catalog>, then set TRIPWORLD_PLACES_DB to that output.")
        print(f"Using operator-provided place catalog: {target}")
        return target
    if indexed and index_is_current(target, metadata["database"]["sha256"]):
        print(f"Place catalog is current: {target}")
        return target
    verified_source = target.is_file() and sha256(target) == metadata["database"]["sha256"]
    if verified_source and not indexed:
        print(f"Place catalog is current: {target}")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="places-install-", dir=target.parent) as directory:
        temporary = Path(directory) / "places.sqlite"
        if verified_source:
            shutil.copyfile(target, temporary)
        else:
            archive = Path(directory) / "places.sqlite.gz"
            with urlopen(metadata["download"]["url"], timeout=120) as response, archive.open("wb") as handle:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > metadata["download"]["size_bytes"]:
                        raise ValueError("Place catalog download exceeds its pinned size")
                    handle.write(chunk)
            if size != metadata["download"]["size_bytes"] or sha256(archive) != metadata["download"]["sha256"]:
                raise ValueError("Place catalog download checksum/size mismatch")
            with gzip.open(archive, "rb") as source, temporary.open("wb") as handle:
                size = 0
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > metadata["database"]["size_bytes"]:
                        raise ValueError("Place database exceeds its pinned size")
                    handle.write(chunk)
            if size != metadata["database"]["size_bytes"] or sha256(temporary) != metadata["database"]["sha256"]:
                raise ValueError("Place database checksum/size mismatch")
        with closing(sqlite3.connect(temporary.as_uri() + "?mode=ro", uri=True)) as database:
            if database.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Place catalog SQLite integrity check failed")
            rows = database.execute("SELECT COUNT(*) FROM places").fetchone()[0]
            if rows != metadata["database"]["rows"]:
                raise ValueError("Place catalog row count mismatch")
        if indexed:
            with closing(sqlite3.connect(temporary)) as database:
                database.execute("PRAGMA cache_size=-32768")
                build_index(database)
                database.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)",
                                 ("installed_source_sha256", json.dumps(metadata["database"]["sha256"])))
                database.commit()
            if not index_is_current(temporary, metadata["database"]["sha256"]):
                raise ValueError("Installed place search index validation failed")
        temporary.replace(target)
    print(f"Installed {rows:,} places at {target}")
    return target


if __name__ == "__main__":
    install()
