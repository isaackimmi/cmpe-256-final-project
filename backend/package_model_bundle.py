"""Package a verified trained ranker and its exact serving assets, without training."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from ml.ranking.online import OnlineRecommender
from ml.ranking.features import feature_paths
from ml.ranking.inference import model_feature_fold
from .destination_catalog import Catalog
from .install_model_bundle import DESCRIPTOR, MAX_BYTES, MAX_EXPANDED_BYTES, digest
from .place_catalog import verify_source

ROOT = Path(__file__).resolve().parents[1]


def package(run_dir: Path, gold_dir: Path, output: Path, *, hybrid_manifest: Path | None = None,
            places_db: Path | None = None) -> str:
    if not output.name.endswith(".tar.gz"):
        raise ValueError("Choose a .tar.gz output filename.")
    with Catalog() as destinations:
        adapter = OnlineRecommender.from_bundle(run_dir, gold_dir, destinations.region_ids(), hybrid_manifest=hybrid_manifest)
    ready = adapter.readiness()
    fold = model_feature_fold(adapter._artifact)
    mode = adapter._artifact["training"]["retrieval_mode"]
    del adapter
    paths = feature_paths(gold_dir, fold)
    files: dict[str, Path | bytes] = {
        "run/manifest.json": run_dir / "manifest.json", "run/ranker.joblib": run_dir / "ranker.joblib",
        "gold/pois_clean.parquet": paths["poi_catalog"],
        f"gold/feat_poi_stats_fold{fold}.parquet": paths["poi_stats"],
        "provenance/tripworld_provenance.zip": ROOT / "backend/artifacts/tripworld_provenance.zip",
    }
    if (run_dir / "rerank.json").is_file():
        files["run/rerank.json"] = run_dir / "rerank.json"
    if mode == "hybrid" and places_db is None:
        raise ValueError("A hybrid deployment bundle needs --places-db for its matching catalog.")
    if places_db is not None:
        previous = os.environ.get("TRIPWORLD_PLACES_DB")
        os.environ["TRIPWORLD_PLACES_DB"] = str(places_db.resolve())
        try:
            verify_source(paths["poi_catalog"])
        finally:
            if previous is None:
                os.environ.pop("TRIPWORLD_PLACES_DB", None)
            else:
                os.environ["TRIPWORLD_PLACES_DB"] = previous
        files["catalogs/places.sqlite"] = places_db
    if hybrid_manifest is not None:
        metadata = json.loads(hybrid_manifest.read_text())
        assets = {"checkpoint": f"hybrid/two_tower_fold{fold}.pt", "embeddings": "gold/poi_embeddings.npy",
                  "embedding_ids": "gold/poi_embedding_ids.parquet"}
        for role, name in assets.items():
            source = (hybrid_manifest.parent / metadata["files"][role]["file"]).resolve()
            if role != "checkpoint" and source != (gold_dir / Path(name).name).resolve():
                raise ValueError("Hybrid embeddings and ID map must belong to the supplied Gold snapshot.")
            files[name] = source
            metadata["files"][role]["file"] = Path(name).name if role == "checkpoint" else f"../{name}"
        # Only relocate references; checkpoint, embeddings, ranker and feature bytes are preserved.
        files["hybrid/hybrid.manifest.json"] = (json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode()
    inventory = {name: digest(value) if isinstance(value, Path) else hashlib.sha256(value).hexdigest()
                 for name, value in files.items()}
    descriptor = {"format_version": 2, "retrieval_mode": mode, "fold": fold,
                  "model_version": ready["model_version"], "readiness": ready, "files": inventory}
    files[DESCRIPTOR] = (json.dumps(descriptor, indent=2, sort_keys=True) + "\n").encode()
    expanded = sum(value.stat().st_size if isinstance(value, Path) else len(value) for value in files.values())
    if expanded > MAX_EXPANDED_BYTES:
        raise ValueError("Serving files exceed the installer's expanded-size limit.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="model-package-", dir=output.parent) as directory:
        staged = Path(directory) / "model.tar.gz"
        with staged.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=3) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for name, value in sorted(files.items()):
                    item = tarfile.TarInfo(name)
                    item.size = value.stat().st_size if isinstance(value, Path) else len(value)
                    item.mode = 0o644
                    with (value.open("rb") if isinstance(value, Path) else io.BytesIO(value)) as source:
                        archive.addfile(item, source)
        if staged.stat().st_size > MAX_BYTES:
            raise ValueError("Compressed bundle exceeds the installer's download-size limit.")
        staged.replace(output)
    checksum = digest(output)
    output.with_name(output.name + ".sha256").write_text(f"{checksum}  {output.name}\n")
    output.with_name(output.name + ".manifest.json").write_text(json.dumps(descriptor, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"archive": str(output), "sha256": checksum, "compressed_bytes": output.stat().st_size,
                      "expanded_bytes": expanded, **ready}, indent=2), flush=True)
    return checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--hybrid-manifest", type=Path)
    parser.add_argument("--places-db", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.run_dir, args.gold_dir, args.output, hybrid_manifest=args.hybrid_manifest, places_db=args.places_db)
