"""Evaluate top-K predictions on an explicit trip-ID sample, plus long-tail recall.

Official metrics come from the unchanged ml.evaluate on a temporary trips table
restricted to the sample (same pattern as evaluate_hybrid_sample.py).

Tail definition: per destination region, take recommendable POIs with visits
v = expm1(log_train_tourist_visits) from feat_poi_stats_fold{fold}.parquet, sort
by v descending (ties by poi_id). HEAD is the smallest prefix whose cumulative v
reaches >= 50% of the region total; TAIL is everything else (incl. zero visits).
Tail Recall@K averages |top-K ∩ tail targets| / |tail targets| over trips with
at least one tail target.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd

from ml import evaluate


def tail_pois(gold: Path, fold: int = 0) -> set[str]:
    stats = pd.read_parquet(gold / f"feat_poi_stats_fold{fold}.parquet",
                            columns=["poi_id", "region_id", "is_recommendable", "log_train_tourist_visits"])
    stats = stats[stats["is_recommendable"].eq(True) & stats["region_id"].notna()].copy()
    stats["v"] = np.expm1(stats["log_train_tourist_visits"].fillna(0.0).astype("float64")).clip(lower=0.0)
    stats = stats.sort_values(["region_id", "v", "poi_id"], ascending=[True, False, True], kind="mergesort")
    cumulative = stats.groupby("region_id", sort=False)["v"].cumsum()
    total = stats.groupby("region_id", sort=False)["v"].transform("sum")
    head = (cumulative - stats["v"]) < 0.5 * total
    return set(stats.loc[~head, "poi_id"])


def tail_recall(preds: pd.DataFrame, targets: pd.DataFrame, tail: set[str], ks=(10, 100)) -> dict:
    """preds: trip_id, poi_id, score. targets: trip_id, poi_id."""
    tail_targets = targets[targets["poi_id"].isin(tail)].drop_duplicates(["trip_id", "poi_id"])
    n_tail = tail_targets.groupby("trip_id").size()
    ranked = (preds.sort_values(["trip_id", "score", "poi_id"], ascending=[True, False, True])
              .drop_duplicates(["trip_id", "poi_id"]))
    ranked["rank"] = ranked.groupby("trip_id").cumcount() + 1
    hits = tail_targets.merge(ranked[["trip_id", "poi_id", "rank"]], on=["trip_id", "poi_id"], how="left")
    out = {"tail_trips": int(len(n_tail))}
    for k in ks:
        got = hits[hits["rank"].le(k)].groupby("trip_id").size().reindex(n_tail.index, fill_value=0)
        out[f"tail_recall_{k}"] = round(float((got / n_tail).mean()) if len(n_tail) else 0.0, 5)
    return out


def sample_metrics(gold: Path, preds: pd.DataFrame, trip_ids, fold: int = 0, tail: set[str] | None = None) -> dict:
    """Official ml.evaluate metrics + tail recall restricted to `trip_ids`."""
    trip_ids = pd.Index(pd.unique(np.asarray(list(trip_ids))))
    preds = preds[preds["trip_id"].isin(trip_ids)][["trip_id", "poi_id", "score"]]
    previous = evaluate.DATA_GOLD_DIR
    try:
        with TemporaryDirectory(prefix="sample-eval-") as temporary, duckdb.connect(config={"threads": 2}) as con:
            root = Path(temporary)
            ids = pd.DataFrame({"trip_id": trip_ids})
            con.register("sample_ids", ids)
            con.read_parquet(str(gold / "trips_multicity.parquet")).create_view("gold_trips")
            con.sql("SELECT t.* FROM gold_trips t JOIN sample_ids USING (trip_id)").write_parquet(str(root / "trips_multicity.parquet"))
            for name in ("trip_targets_exploded.parquet", "pois_clean.parquet"):
                (root / name).symlink_to((gold / name).resolve())
            preds.to_parquet(root / "preds.parquet", index=False)
            evaluate.DATA_GOLD_DIR = root
            result = evaluate.evaluate_predictions(root / "preds.parquet", fold)
            targets = con.execute(
                "SELECT t.trip_id, t.poi_id FROM read_parquet(?) t JOIN sample_ids USING (trip_id)",
                [str(gold / "trip_targets_exploded.parquet")]).df()
    finally:
        evaluate.DATA_GOLD_DIR = previous
    result.update(tail_recall(preds, targets, tail_pois(gold, fold) if tail is None else tail))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--preds", type=Path, required=True, help="Parquet with trip_id, poi_id, score.")
    parser.add_argument("--sample", type=Path, required=True, help="Parquet whose distinct trip_id define the sample.")
    parser.add_argument("--fold", type=int, default=0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    sample = pd.read_parquet(args.sample, columns=["trip_id"])["trip_id"].unique()
    preds = pd.read_parquet(args.preds)
    if "score" not in preds.columns and "stage1_score" in preds.columns:
        preds = preds.rename(columns={"stage1_score": "score"})
    metrics = sample_metrics(args.gold_dir, preds, sample, args.fold)
    print(json.dumps(metrics, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(metrics, indent=2) + "\n")
