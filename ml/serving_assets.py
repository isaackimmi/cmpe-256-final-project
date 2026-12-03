"""Checks shared by the startup loaders for the recommendation models."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re


class ArtifactError(ValueError):
    """A required serving asset is missing or does not match its manifest."""


@dataclass(frozen=True)
class FeatureSnapshot:
    dataset_revision: str
    fold: int
    poi_catalog_sha256: str
    poi_stats_sha256: str


def sha256_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ArtifactError(f"Cannot read serving manifest {path}: {error}") from error
    if not isinstance(manifest, dict):
        raise ArtifactError(f"Serving manifest {path} must be a JSON object.")
    return manifest


def verify_hash(path: Path, expected: object) -> None:
    if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ArtifactError(f"Missing or invalid SHA-256 for {path}.")
    try:
        actual = sha256_file(path)
    except OSError as error:
        raise ArtifactError(f"Cannot read serving asset {path}: {error}") from error
    if actual != expected:
        raise ArtifactError(f"Serving asset {path} does not match its SHA-256.")
