"""Package an existing trusted ranker run and matching Gold files for deployment.

This command does not train or select a model. The strict online loader validates
the supplied run and feature hashes before any release archive is published.
"""
import argparse
import gzip
import hashlib
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from ml.ranking.online import OnlineRecommender
from ml.ranking.features import feature_paths
from ml.ranking.inference import model_feature_fold
from .destination_catalog import Catalog


def package(run_dir: Path, gold_dir: Path, output: Path) -> str:
    with Catalog() as destinations:
        adapter = OnlineRecommender.from_bundle(run_dir, gold_dir, destinations.region_ids())
    if adapter.required_warm_request_fields:
        raise ValueError("This bundle requires request fields the current planner does not collect.")
    fold = model_feature_fold(adapter._artifact)
    paths = feature_paths(gold_dir, fold)
    files = {"run/manifest.json": run_dir / "manifest.json", "run/ranker.joblib": run_dir / "ranker.joblib",
             "gold/pois_clean.parquet": paths["poi_catalog"],
             f"gold/feat_poi_stats_fold{fold}.parquet": paths["poi_stats"]}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="model-package-", dir=output.parent) as directory:
        staged = Path(directory) / "model.tar.gz"
        with staged.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for name, path in sorted(files.items()):
                    metadata = tarfile.TarInfo(name)
                    metadata.size = path.stat().st_size
                    metadata.mode = 0o644
                    with path.open("rb") as source:
                        archive.addfile(metadata, source)
        staged.replace(output)
    with output.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    print(f"Bundle: {output}\nSHA-256: {checksum}")
    return checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.run_dir, args.gold_dir, args.output)
