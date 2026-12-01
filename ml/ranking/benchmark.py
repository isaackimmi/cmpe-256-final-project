"""Compare a Stage 2 run with Stage 1 on the same official Gold holdout."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from ml import evaluate
from ml.config import DATA_GOLD_DIR
from ml.ranking.features import sha256_file
from ml.ranking.inference import model_feature_fold, verify_artifact_sources


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True, help="Directory produced by train_ranker --run-dir")
    parser.add_argument("--gold-dir", type=Path, default=DATA_GOLD_DIR)
    args = parser.parse_args()
    try:
        manifest = json.loads((args.run_dir / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("The run manifest must be an object.")
        fold = model_feature_fold(manifest)
        version = manifest["model_version"]
        if not {"trips", "targets", "poi_catalog"} <= set(manifest["inputs"]):
            raise ValueError("The run manifest lacks evaluation input hashes.")
        verify_artifact_sources(manifest, {
            "trips": args.gold_dir / "trips_multicity.parquet",
            "targets": args.gold_dir / "trip_targets_exploded.parquet",
            "poi_catalog": args.gold_dir / "pois_clean.parquet",
        })
        for name in ("ranker.joblib", "stage1.parquet", "predictions.parquet"):
            if sha256_file(args.run_dir / name) != manifest["outputs"][name]:
                raise ValueError(f"{name} differs from the run manifest.")
        # The shared evaluator resolves its inputs through this module setting.
        evaluate.DATA_GOLD_DIR = args.gold_dir
        baseline = evaluate.evaluate_predictions(args.run_dir / "stage1.parquet", fold=fold)
        ranker = evaluate.evaluate_predictions(args.run_dir / "predictions.parquet", fold=fold)
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        parser.exit(1, f"Stage 2 benchmark: {exc}\n")
    print(json.dumps({
        "fold": fold, "model_version": version,
        "stage1": baseline, "stage2": ranker,
        "delta_ndcg_10": round(ranker["ndcg_10"] - baseline["ndcg_10"], 5),
        "delta_recall_10": round(ranker["recall_10"] - baseline["recall_10"], 5),
    }, indent=2))


if __name__ == "__main__":
    main()
