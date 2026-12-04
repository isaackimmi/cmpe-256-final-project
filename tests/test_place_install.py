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
        db.execute("CREATE TABLE places(id TEXT)")
        db.execute("INSERT INTO places VALUES ('real-id')")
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


def test_hybrid_catalog_is_selected_without_downloading_the_older_catalog(tmp_path, monkeypatch):
    import backend.place_catalog as places
    active = tmp_path / "active"
    bundled = active / "catalogs/places.sqlite"
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b"already validated by model installer")
    monkeypatch.setattr("backend.install_place_catalog.ACTIVE", active)
    monkeypatch.setattr(places, "ACTIVE", active)
    monkeypatch.delenv("TRIPWORLD_PLACES_DB", raising=False)
    with patch("backend.install_place_catalog.urlopen", side_effect=AssertionError("Unexpected catalog download")):
        assert install() == bundled
    assert places.database_path() == bundled
    monkeypatch.setenv("TRIPWORLD_PLACES_DB", str(tmp_path / "operator.sqlite"))
    assert places.database_path() == tmp_path / "operator.sqlite"
