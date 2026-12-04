"""Install an operator-approved model release; never fit a model during deploy.

The tar.gz contains run/{manifest.json,ranker.joblib} and matching Gold files.
Version-2 descriptors also bind hybrid assets and the matching place catalog. The operator supplies an HTTPS URL and an independently verified
archive checksum. A release is staged and checked before switching the active
directory; interrupted or invalid downloads preserve the prior release. Version-2
bundles additionally support hybrid checkpoints, embeddings and matching catalogs.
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
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
DESCRIPTOR = "model-bundle.json"
REQUIRED = {"run/manifest.json", "run/ranker.joblib", "gold/pois_clean.parquet"}


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def allowed_member(name: str) -> bool:
    return (name in REQUIRED | {DESCRIPTOR, "run/rerank.json", "hybrid/hybrid.manifest.json",
                               "gold/poi_embeddings.npy", "gold/poi_embedding_ids.parquet",
                               "catalogs/places.sqlite", "provenance/tripworld_provenance.zip"}
            or re.fullmatch(r"(?:gold/feat_poi_stats_fold[0-4]\.parquet|hybrid/two_tower_fold[0-4]\.pt)", name) is not None)


def validate_inventory(root: Path, inventory: dict) -> None:
    names = set(inventory)
    if (not all(isinstance(name, str) and allowed_member(name) and isinstance(checksum, str)
                and re.fullmatch(r"[a-f0-9]{64}", checksum) for name, checksum in inventory.items())
            or not REQUIRED <= names):
        raise ValueError("Model archive needs a run manifest, trained ranker, POI catalog, and one fold-statistics file.")
    if DESCRIPTOR not in names:
        folds = {name for name in names if re.fullmatch(r"gold/feat_poi_stats_fold[0-4]\.parquet", name)}
        if len(folds) != 1 or names != REQUIRED | folds:
            raise ValueError("Model archive needs a run manifest, trained ranker, POI catalog, and one fold-statistics file.")
        return  # Backwards-compatible four-file popularity releases.
    metadata = json.loads((root / DESCRIPTOR).read_text())
    if not isinstance(metadata, dict):
        raise ValueError("Invalid model bundle descriptor.")
    fold, mode = metadata.get("fold"), metadata.get("retrieval_mode")
    if (metadata.get("format_version") != 2 or type(fold) is not int or fold not in range(5)
            or mode not in ("popularity", "hybrid") or metadata.get("files") != {
                name: checksum for name, checksum in inventory.items() if name != DESCRIPTOR}):
        raise ValueError("Invalid model bundle descriptor or file checksums.")
    required = REQUIRED | {DESCRIPTOR, f"gold/feat_poi_stats_fold{fold}.parquet", "provenance/tripworld_provenance.zip"}
    optional = {"run/rerank.json", "catalogs/places.sqlite"}
    if mode == "hybrid":
        required |= {"hybrid/hybrid.manifest.json", f"hybrid/two_tower_fold{fold}.pt",
                     "gold/poi_embeddings.npy", "gold/poi_embedding_ids.parquet", "catalogs/places.sqlite"}
        manifest = json.loads((root / "hybrid/hybrid.manifest.json").read_text())
        if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
            raise ValueError("Invalid hybrid manifest.")
        for role, name in {"checkpoint": f"hybrid/two_tower_fold{fold}.pt", "embeddings": "gold/poi_embeddings.npy",
                           "embedding_ids": "gold/poi_embedding_ids.parquet"}.items():
            expected = Path(name).name if role == "checkpoint" else f"../{name}"
            if manifest.get("files", {}).get(role) != {"file": expected, "sha256": inventory.get(name)}:
                raise ValueError("Hybrid manifest contains unexpected asset paths or checksums.")
    run = json.loads((root / "run/manifest.json").read_text())
    if (not isinstance(run, dict) or not isinstance(run.get("training"), dict)
            or not isinstance(run.get("evaluation"), dict) or not required <= names or not names <= required | optional
            or run.get("training", {}).get("retrieval_mode") != mode
            or run.get("evaluation", {}).get("fold") != fold
            or run.get("model_version") != metadata.get("model_version")):
        raise ValueError("Model bundle contents do not match the declared retrieval mode, fold, or version.")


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
        try:
            validate_inventory(release, inventory)
            valid = all((release / name).is_file() and not (release / name).is_symlink()
                        and digest(release / name) == expected for name, expected in inventory.items())
        except (ValueError, KeyError, TypeError, OSError):
            valid = False
        if not valid:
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
            inventory, expanded = {}, 0
            with tarfile.open(archive, "r:gz") as bundle:
                for member in bundle:
                    if member.isdir() and member.name.rstrip("/") in {"run", "gold", "hybrid", "catalogs", "provenance"}:
                        continue
                    name = member.name
                    if not member.isfile() or name in inventory or not allowed_member(name) or member.size < 0:
                        raise ValueError("Model archive contains an unexpected, duplicate, or unsafe member.")
                    expanded += member.size
                    if expanded > MAX_EXPANDED_BYTES:
                        raise ValueError(f"Expanded model archive exceeds {MAX_EXPANDED_BYTES // (1024 * 1024)} MiB.")
                    target = payload / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    checksummer = hashlib.sha256()
                    with bundle.extractfile(member) as source, target.open("wb") as output:
                        while chunk := source.read(1024 * 1024):
                            output.write(chunk)
                            checksummer.update(chunk)
                    inventory[name] = checksummer.hexdigest()
            validate_inventory(payload, inventory)
            (payload / "installed.json").write_text(json.dumps(inventory, sort_keys=True))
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
