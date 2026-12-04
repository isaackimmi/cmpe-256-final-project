"""Install an operator-approved model release; never fit a model during deploy.

The tar.gz must contain run/{manifest.json,ranker.joblib} and the two matching
Gold Parquets. The operator supplies an HTTPS URL and an independently verified
archive checksum. A release is staged and checked before switching the active
directory; interrupted or invalid downloads preserve the prior release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1] / "data" / "model-serving"
ACTIVE = ROOT / "current"
MAX_BYTES = 2 * 1024 * 1024 * 1024
REQUIRED = {"run/manifest.json", "run/ranker.joblib", "gold/pois_clean.parquet"}


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def install(url: str, checksum: str, root: Path = ROOT) -> Path:
    if urlsplit(url).scheme != "https" or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("Model bundle requires an HTTPS URL and its lowercase SHA-256 checksum.")
    root.mkdir(parents=True, exist_ok=True)
    release = root / checksum
    index = release / "installed.json"
    if index.is_file():
        inventory = json.loads(index.read_text())
        if not isinstance(inventory, dict):
            raise ValueError("Cached model release inventory is invalid.")
        valid_names = (set(inventory) == REQUIRED | {name for name in inventory
                       if re.fullmatch(r"gold/feat_poi_stats_fold[0-4]\.parquet", name)})
        if not valid_names or len(inventory) != 4 or any(
            not (release / name).is_file() or digest(release / name) != expected
            for name, expected in inventory.items()
        ):
            raise ValueError("Cached model release was modified; restore it before retrying.")
    else:
        with TemporaryDirectory(prefix="model-install-", dir=root) as directory:
            temporary = Path(directory)
            archive = temporary / "bundle.tar.gz"
            request = Request(url, headers={"User-Agent": "TripWorld-model-installer/1"})
            with urlopen(request, timeout=120) as response, archive.open("wb") as output:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ValueError(f"Model archive exceeds the {MAX_BYTES // (1024 * 1024)} MiB download limit.")
                    output.write(chunk)
            if digest(archive) != checksum:
                raise ValueError("Model archive SHA-256 mismatch.")
            payload = temporary / "payload"
            payload.mkdir()
            names, expanded = set(), 0
            with tarfile.open(archive, "r:gz") as bundle:
                for member in bundle:
                    if member.isdir() and member.name.rstrip("/") in {"run", "gold"}:
                        continue
                    name = member.name
                    if (not member.isfile() or name in names
                            or not (name in REQUIRED or re.fullmatch(r"gold/feat_poi_stats_fold[0-4]\.parquet", name))):
                        raise ValueError("Model archive contains an unexpected, duplicate, or unsafe member.")
                    expanded += member.size
                    if expanded > MAX_BYTES:
                        raise ValueError(f"Expanded model archive exceeds {MAX_BYTES // (1024 * 1024)} MiB.")
                    target = payload / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.extractfile(member) as source, target.open("wb") as output:
                        while chunk := source.read(1024 * 1024):
                            output.write(chunk)
                    names.add(name)
            if not REQUIRED <= names or len(names) != 4:
                raise ValueError("Model archive needs a run manifest, trained ranker, POI catalog, and one fold-statistics file.")
            (payload / "installed.json").write_text(json.dumps({name: digest(payload / name) for name in sorted(names)}))
            payload.replace(release)
    pointer = root / "current.next"
    pointer.unlink(missing_ok=True)
    pointer.symlink_to(checksum, target_is_directory=True)
    pointer.replace(root / "current")
    print(f"Model release installed and selected: {checksum[:12]}")
    return root / "current"


def main(*, required: bool = False) -> None:
    url = os.getenv("TRIPWORLD_MODEL_BUNDLE_URL")
    checksum = os.getenv("TRIPWORLD_MODEL_BUNDLE_SHA256")
    if bool(url) != bool(checksum):
        raise ValueError("Set both TRIPWORLD_MODEL_BUNDLE_URL and TRIPWORLD_MODEL_BUNDLE_SHA256.")
    if url:
        install(url, checksum)
    elif required:
        raise ValueError(
            "Render needs a recommendation model before startup. Set both "
            "TRIPWORLD_MODEL_BUNDLE_URL and TRIPWORLD_MODEL_BUNDLE_SHA256 in the service environment; "
            "the place-search database is a separate artifact."
        )
    else:
        print("No model download configured. Provision custom model paths or set the bundle URL/checksum; /ready verifies availability.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--required", action="store_true", help="Fail the deployment build when no model download is configured.")
    main(required=parser.parse_args().required)
