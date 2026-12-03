"""Exercise release installation offline, including failure-safe replacement."""
import gzip
import json
import sqlite3
from contextlib import nullcontext
from unittest.mock import patch

import pytest

from backend.install_place_catalog import install, sha256


@pytest.fixture
def release(tmp_path, monkeypatch):
    monkeypatch.delenv("TRIPWORLD_PLACES_DB", raising=False)
    source = tmp_path / "source.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE places(id TEXT, name TEXT, region_id TEXT, locality TEXT, category TEXT, lng REAL, lat REAL, search_name TEXT, sort_name TEXT)")
        db.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO places VALUES ('real-id','Alpha Cafe','region',NULL,NULL,0,0,'alpha cafe','alpha cafe')")
    archive = tmp_path / "places.sqlite.gz"
    archive.write_bytes(gzip.compress(source.read_bytes(), mtime=0))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "database": {"sha256": sha256(source), "size_bytes": source.stat().st_size, "rows": 1},
        "download": {"url": archive.as_uri(), "sha256": sha256(archive), "size_bytes": archive.stat().st_size},
    }))
    return manifest, archive, tmp_path / "installed.sqlite"


def test_install_and_offline_reuse(release):
    manifest, _, target = release
    assert install(manifest, target) == target
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT id FROM places").fetchall() == [("real-id",)]
    with patch("backend.install_place_catalog.urlopen", side_effect=AssertionError("Unexpected download")):
        assert install(manifest, target) == target


@pytest.mark.parametrize("failure", ["download_hash", "database_hash", "rows", "corrupt_gzip", "network"])
def test_failed_install_preserves_previous_catalog(release, failure):
    manifest, archive, target = release
    target.write_bytes(b"previous catalog")
    metadata = json.loads(manifest.read_text())
    if failure == "download_hash":
        metadata["download"]["sha256"] = "0" * 64
    elif failure == "database_hash":
        metadata["database"]["sha256"] = "0" * 64
    elif failure == "rows":
        metadata["database"]["rows"] = 2
    elif failure == "corrupt_gzip":
        archive.write_bytes(b"invalid gzip")
        metadata["download"].update(sha256=sha256(archive), size_bytes=archive.stat().st_size)
    manifest.write_text(json.dumps(metadata))
    with patch("backend.install_place_catalog.urlopen", side_effect=OSError("Offline")) if failure == "network" else nullcontext():
        with pytest.raises((ValueError, OSError)):
            install(manifest, target)
    assert target.read_bytes() == b"previous catalog"
    assert list(target.parent.glob("places-install-*")) == []


def test_custom_database_is_never_overwritten(release, monkeypatch):
    manifest, _, target = release
    monkeypatch.setenv("TRIPWORLD_PLACES_DB", str(target))
    with pytest.raises(FileNotFoundError, match="Custom TRIPWORLD_PLACES_DB"):
        install(manifest)
    target.write_bytes(b"operator managed")
    with patch("backend.install_place_catalog.urlopen", side_effect=AssertionError("Unexpected download")):
        assert install(manifest) == target
    assert target.read_bytes() == b"operator managed"


def request_indexes(manifest):
    metadata = json.loads(manifest.read_text())
    metadata['search_index_version'] = 2
    manifest.write_text(json.dumps(metadata))


def test_indexes_downloaded_catalog_then_reuses_it_offline(release):
    from backend.place_search_index import query
    manifest, _, target = release
    request_indexes(manifest)
    install(manifest, target)
    sql, arguments = query('cafe')
    with sqlite3.connect(target) as db:
        assert db.execute(sql, (*arguments, 21, 0)).fetchone()[0] == 'real-id'
    with patch('backend.install_place_catalog.urlopen', side_effect=AssertionError('Unexpected download')):
        assert install(manifest, target) == target


def test_legacy_cached_release_is_upgraded_without_downloading(release):
    manifest, archive, target = release
    request_indexes(manifest)
    target.write_bytes(gzip.decompress(archive.read_bytes()))
    with patch('backend.install_place_catalog.urlopen', side_effect=AssertionError('Unexpected download')):
        install(manifest, target)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT value FROM metadata WHERE key='search_index_version'").fetchone()[0] == '2'


def test_failed_index_build_preserves_existing_catalog(release):
    manifest, archive, target = release
    request_indexes(manifest)
    original = gzip.decompress(archive.read_bytes())
    target.write_bytes(original)
    with patch('backend.install_place_catalog.build_index', side_effect=ValueError('Unsupported FTS5')):
        with pytest.raises(ValueError, match='Unsupported FTS5'):
            install(manifest, target)
    assert target.read_bytes() == original
    assert list(target.parent.glob('places-install-*')) == []


def test_unindexed_custom_catalog_requires_explicit_migration(release, monkeypatch):
    manifest, archive, target = release
    request_indexes(manifest)
    target.write_bytes(gzip.decompress(archive.read_bytes()))
    original = target.read_bytes()
    monkeypatch.setenv('TRIPWORLD_PLACES_DB', str(target))
    with pytest.raises(ValueError, match='needs indexes'):
        install(manifest)
    assert target.read_bytes() == original


def test_indexed_cache_with_another_source_hash_is_not_reused(release):
    manifest, _, target = release
    request_indexes(manifest)
    install(manifest, target)
    original = target.read_bytes()
    metadata = json.loads(manifest.read_text())
    metadata['database']['sha256'] = '0' * 64
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match='database checksum'):
        install(manifest, target)
    assert target.read_bytes() == original
