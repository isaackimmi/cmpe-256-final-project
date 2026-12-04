"""Install the versioned past-place database for local development and Render.

The checked-in manifest pins the download and database checksums. No cleaning or
ML dependencies are needed to install an already built release. Existing custom
catalogs selected through TRIPWORLD_PLACES_DB are left under the operator's control.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from .place_catalog import DEFAULT_DATABASE
from .install_model_bundle import ACTIVE

MANIFEST = Path(__file__).parent / "artifacts" / "places.manifest.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install(manifest_path: Path = MANIFEST, output: Path | None = None) -> Path:
    bundled = ACTIVE / "catalogs/places.sqlite"
    if output is None and not os.getenv("TRIPWORLD_PLACES_DB") and bundled.is_file():
        print(f"Using the installed model's matching place catalog: {bundled}")
        return bundled.resolve()
    metadata = json.loads(manifest_path.read_text())
    custom = os.environ.get("TRIPWORLD_PLACES_DB") if output is None else None
    target = (output or (Path(custom) if custom else DEFAULT_DATABASE)).resolve()
    if custom:
        if not target.is_file():
            raise FileNotFoundError(f"Custom TRIPWORLD_PLACES_DB does not exist: {target}")
        print(f"Using operator-provided place catalog: {target}")
        return target
    if target.is_file() and sha256(target) == metadata["database"]["sha256"]:
        print(f"Place catalog is current: {target}")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="places-install-", dir=target.parent) as directory:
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
        temporary = Path(directory) / "places.sqlite"
        with gzip.open(archive, "rb") as source, temporary.open("wb") as handle:
            size = 0
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > metadata["database"]["size_bytes"]:
                    raise ValueError("Place database exceeds its pinned size")
                handle.write(chunk)
        if size != metadata["database"]["size_bytes"] or sha256(temporary) != metadata["database"]["sha256"]:
            raise ValueError("Place database checksum/size mismatch")
        with sqlite3.connect(temporary.as_uri() + "?mode=ro", uri=True) as database:
            if database.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Place catalog SQLite integrity check failed")
            rows = database.execute("SELECT COUNT(*) FROM places").fetchone()[0]
            if rows != metadata["database"]["rows"]:
                raise ValueError("Place catalog row count mismatch")
        temporary.replace(target)
    print(f"Installed {rows:,} places at {target}")
    return target


if __name__ == "__main__":
    install()
