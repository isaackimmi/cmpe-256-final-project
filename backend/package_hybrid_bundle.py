"""Package the verified local hybrid models/data without changing saved weights.

This is a portable local handoff, not the smaller four-file Render installer
format. Large embeddings belong in an artifact download, not regular Git.
"""

import argparse
import io
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile

from backend.destination_catalog import Catalog
from backend.place_catalog import verify_source
from ml.ranking.online import OnlineRecommender
from ml.serving_assets import sha256_file

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "tripworld-hybrid-local-v1"


def package(data: Path, output: Path, prefix: str = PREFIX):
    if not output.name.endswith(".tar.gz"):
        raise ValueError("Choose a .tar.gz output filename for the portable archive.")
    run, gold, hybrid = data / "hybrid-ranking-run", data / "gold", data / "hybrid-serving"
    with Catalog(ROOT / "backend/artifacts/tripworld_destinations.sqlite") as destinations:
        engine = OnlineRecommender.from_bundle(run, gold, destinations.region_ids(),
                                              hybrid_manifest=hybrid / "hybrid.manifest.json")
    ready = engine.readiness()
    fold = engine._artifact["evaluation"]["fold"]
    del engine  # Release full model/index memory before hashing/compressing GB files.
    previous = os.environ.get("TRIPWORLD_PLACES_DB")
    os.environ["TRIPWORLD_PLACES_DB"] = str((data / "backend/places.sqlite").resolve())
    try:
        verify_source(gold / "pois_clean.parquet")
    finally:
        if previous is None:
            os.environ.pop("TRIPWORLD_PLACES_DB", None)
        else:
            os.environ["TRIPWORLD_PLACES_DB"] = previous
    files = {"run/ranker.joblib": run / "ranker.joblib", "run/manifest.json": run / "manifest.json",
             "hybrid/hybrid.manifest.json": hybrid / "hybrid.manifest.json",
             f"hybrid/two_tower_fold{fold}.pt": hybrid / f"two_tower_fold{fold}.pt",
             "gold/pois_clean.parquet": gold / "pois_clean.parquet",
             f"gold/feat_poi_stats_fold{fold}.parquet": gold / f"feat_poi_stats_fold{fold}.parquet",
             "gold/poi_embeddings.npy": gold / "poi_embeddings.npy",
             "gold/poi_embedding_ids.parquet": gold / "poi_embedding_ids.parquet",
             "catalogs/places.sqlite": data / "backend/places.sqlite",
             "catalogs/tripworld_destinations.sqlite": ROOT / "backend/artifacts/tripworld_destinations.sqlite",
             "catalogs/tripworld_provenance.zip": ROOT / "backend/artifacts/tripworld_provenance.zip",
             "runtime/requirements.txt": ROOT / "backend/requirements.txt"}
    if (run / "rerank.json").exists():
        # Optional serving-time reordering (ml.ranking.online); without it the bundle would serve a different order.
        files["run/rerank.json"] = run / "rerank.json"
    # Preserve the manifest's relative asset references by keeping gold a sibling.
    metadata = json.loads((hybrid / "hybrid.manifest.json").read_text())
    for role, expected in {"checkpoint": files[f"hybrid/two_tower_fold{fold}.pt"],
                           "embeddings": files["gold/poi_embeddings.npy"],
                           "embedding_ids": files["gold/poi_embedding_ids.parquet"]}.items():
        if (hybrid / metadata["files"][role]["file"]).resolve() != expected.resolve():
            raise ValueError("Hybrid asset paths must use the build runner's portable sibling layout.")
    inventory = {"format_version": 1, "readiness": ready,
                 "environment": {"python": platform.python_version(), "system": platform.system(),
                                 "machine": platform.machine(),
                                 "packages": {name: version(name) for name in
                                   ("torch", "lightgbm", "joblib", "numpy", "pandas", "pyarrow", "scikit-learn", "duckdb")}},
                 "code_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                 "files": {name: {"sha256": sha256_file(path), "bytes": path.stat().st_size}
                           for name, path in files.items()},
                 "scope": "local retrospective hybrid diagnostic; no production quality claim"}
    instructions = f"""# Local hybrid model bundle

Use the PR #28 checkout and its Python dependencies. This folder contains the
saved Two-Tower model, place-similarity vectors, matching LightGBM ranker, place
data/statistics, and search catalogs. No API keys or user-session tokens are
included. The original upstream notices are in catalogs/tripworld_provenance.zip.

For the validated Linux CPU/Python 3.12 setup, install runtime/requirements.txt
and torch=={version('torch')} from https://download.pytorch.org/whl/cpu. The exact
package versions are recorded in artifact-manifest.json. Text-encoding
dependencies are unnecessary for serving the already encoded place vectors.

Set these paths to this extracted folder before starting the backend:

- TRIPWORLD_RANKER_RUN_DIR: run/
- TRIPWORLD_GOLD_DIR: gold/
- TRIPWORLD_HYBRID_MANIFEST: hybrid/hybrid.manifest.json
- TRIPWORLD_PLACES_DB: catalogs/places.sqlite
- TRIPWORLD_DESTINATIONS_DB: catalogs/tripworld_destinations.sqlite

Use absolute paths. Start FastAPI from the repository root. /ready must return
the trained model version. Requests supply destination, visited-place IDs,
dest_month (1-12), and home_region_id. The Next.js MODEL_API_URL points to this
local backend. Feedback generation additionally needs a signing key; interpreting
votes needs your Gemini credentials, supplied separately through the environment.

See docs/LOCAL_HYBRID.md in the checkout for setup and verification. This bundle
does not train models or deploy services when extracted. It is not compatible
with the four-file popularity-only automatic Render bundle installer.
"""
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    with tarfile.open(temporary, "w:gz", compresslevel=1) as archive:
        for name, path in sorted(files.items()):
            item = tarfile.TarInfo(f"{prefix}/{name}")
            item.size, item.mode = path.stat().st_size, 0o644
            with path.open("rb") as source:
                archive.addfile(item, source)
        for name, text in {"README.md": instructions, "artifact-manifest.json": json.dumps(inventory, indent=2) + "\n"}.items():
            content = text.encode()
            item = tarfile.TarInfo(f"{prefix}/{name}")
            item.size, item.mode = len(content), 0o644
            archive.addfile(item, io.BytesIO(content))
    temporary.replace(output)
    checksum = sha256_file(output)
    output.with_name(output.name + ".sha256").write_text(f"{checksum}  {output.name}\n")
    output.with_name(output.name + ".manifest.json").write_text(json.dumps(inventory, indent=2) + "\n")
    print(json.dumps({"archive": str(output), "bytes": output.stat().st_size, "sha256": checksum, **ready}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prefix", default=PREFIX, help="Top-level folder name inside the archive")
    args = parser.parse_args()
    package(args.data_dir, args.output, args.prefix)
