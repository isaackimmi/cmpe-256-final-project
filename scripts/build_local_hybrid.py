"""Run the existing hybrid export/ranker pipeline and record each stage locally.

Gold tables must already be prepared. This script preserves Two-Tower weights;
it fits the existing LightGBM algorithm to the actual hybrid candidates rather
than relabeling the popularity-trained checkpoint. No deployment is performed.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
REVISION = "254f142dfef42104783754019f7b7f4cfbf8d9a8"
ENCODER = "BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
MODEL = "lgbm_hybrid_local_v1"


def build(wait_for_encoder: int | None, trips_per_fold: int):
    status_path = ROOT / "data/hybrid-build-status.json"
    status_path.parent.mkdir(exist_ok=True)

    def status(stage, **details):
        value = {"stage": stage, **details}
        status_path.write_text(json.dumps(value, indent=2) + "\n")
        print(json.dumps(value), flush=True)

    try:
        if wait_for_encoder:
            while True:
                process = Path(f"/proc/{wait_for_encoder}")
                if not process.exists():
                    break
                command = (process / "cmdline").read_bytes()
                if b"ml.retrieval.encode_pois_benchmark" not in command:
                    raise RuntimeError("The encoder PID no longer identifies the expected encoding process.")
                status("encoding", completed_chunks=len(list((ROOT / "data/gold/_poi_emb_chunks").glob("chunk_*.npy"))))
                time.sleep(30)
        for name in ("poi_embeddings.npy", "poi_embedding_ids.parquet"):
            if not (ROOT / "data/gold" / name).is_file():
                raise FileNotFoundError(f"Generate data/gold/{name} before running the hybrid pipeline.")
        stages = [
            ("export", ["-m", "ml.retrieval.export_hybrid_bundle", "--dataset-revision", REVISION,
                        "--encoder-version", ENCODER, "--trips-per-fold", str(trips_per_fold)]),
            ("ranking", ["-m", "ml.ranking.train_ranker", "--candidates", "data/gold/candidates_hybrid_top100_fold0.parquet",
                         "--gold-dir", "data/gold", "--val-fold", "0", "--threads", "4", "--memory-limit", "2GB",
                         "--dataset-revision", REVISION, "--name", MODEL, "--run-dir", "data/hybrid-ranking-run"]),
            ("evaluation", ["-m", "ml.retrieval.evaluate_hybrid_sample"]),
        ]
        for stage, arguments in stages:
            log = ROOT / "data" / f"hybrid-{stage}.log"
            status(stage, log=str(log))
            with log.open("w") as handle:
                subprocess.run([sys.executable, "-u", *arguments], cwd=ROOT, stdout=handle,
                               stderr=subprocess.STDOUT, check=True)
        status("assets_ready", model_version=MODEL, run_dir="data/hybrid-ranking-run",
               hybrid_manifest="data/hybrid-serving/hybrid.manifest.json")
    except Exception as error:
        status("failed", error=str(error))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait-for-encoder-pid", type=int)
    parser.add_argument("--trips-per-fold", type=int, default=2000)
    args = parser.parse_args()
    if args.trips_per_fold < 1:
        parser.error("--trips-per-fold must be positive")
    build(args.wait_for_encoder_pid, args.trips_per_fold)
