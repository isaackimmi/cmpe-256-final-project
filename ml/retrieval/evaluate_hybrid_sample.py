"""Compare popularity, hybrid retrieval, and ranking on the same sampled holdout.

Uses the unchanged official evaluator with a temporary, explicitly scoped trips
table. Unselected trips are not misreported as recommendation failures. This is
a retrospective local diagnostic, not a full-data or pre-trip benchmark.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from ml import evaluate
from ml.ranking.inference import verify_artifact_sources
from ml.serving_assets import sha256_file


def benchmark(gold: Path, run: Path, output: Path):
    manifest = json.loads((run / "manifest.json").read_text())
    fold = manifest["evaluation"]["fold"]
    verify_artifact_sources(manifest, {
        "trips": gold / "trips_multicity.parquet", "targets": gold / "trip_targets_exploded.parquet",
        "poi_catalog": gold / "pois_clean.parquet",
    })
    for name in ("stage1.parquet", "predictions.parquet"):
        if sha256_file(run / name) != manifest["outputs"][name]:
            raise ValueError(f"Run output {name} differs from the training manifest.")
    previous = evaluate.DATA_GOLD_DIR
    try:
        with TemporaryDirectory(prefix="hybrid-eval-") as temporary, duckdb.connect(config={"threads": 2}) as con:
            root = Path(temporary)
            # Parameters are used for all user-supplied paths.
            trips = con.read_parquet(str(gold / "trips_multicity.parquet"))
            predicted = con.read_parquet(str(run / "stage1.parquet"))
            predicted.project("trip_id").distinct().create_view("sample_ids")
            trips.create_view("gold_trips")
            con.sql("SELECT t.* FROM gold_trips t JOIN sample_ids USING (trip_id)").write_parquet(str(root / "trips_multicity.parquet"))
            for name in ("trip_targets_exploded.parquet", "pois_clean.parquet"):
                (root / name).symlink_to((gold / name).resolve())
            popularity = con.read_parquet(str(gold / f"candidates_popularity_top100_fold{fold}.parquet"))
            popularity.create_view("popularity")
            con.execute("SELECT p.trip_id, p.poi_id, p.stage1_score AS score FROM popularity p JOIN sample_ids USING (trip_id) WHERE p.fold = ?", [fold])
            con.df().to_parquet(root / "popularity.parquet", index=False)
            evaluate.DATA_GOLD_DIR = root
            result = {"scope": "same sampled retrospective holdout; no claim of full or pre-trip evaluation",
                      "fold": fold, "model_version": manifest["model_version"],
                      "popularity": evaluate.evaluate_predictions(root / "popularity.parquet", fold),
                      "hybrid": evaluate.evaluate_predictions(run / "stage1.parquet", fold),
                      "hybrid_lightgbm": evaluate.evaluate_predictions(run / "predictions.parquet", fold)}
    finally:
        evaluate.DATA_GOLD_DIR = previous
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-dir", type=Path, default=Path("data/gold"))
    parser.add_argument("--run-dir", type=Path, default=Path("data/hybrid-ranking-run"))
    parser.add_argument("--output", type=Path, default=Path("data/hybrid-evaluation.json"))
    args = parser.parse_args()
    benchmark(args.gold_dir, args.run_dir, args.output)
