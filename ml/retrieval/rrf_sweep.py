"""Run the online hybrid retriever under several RRF settings on a trip set.

w_pop=0, w_sem=0 yields the Two-Tower-alone top-100 through the serving path.
Modes:
  sweep: fold trips whose users are not in --sample, grid over w_pop x w_sem.
  sample: the exact --sample trips under the listed --settings.
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import torch

from ml.ranking.serving import RecommendationRanker
from ml.retrieval.sample_eval import sample_metrics, tail_pois
from ml.retrieval.serving import eligible_pois, load_poi_tables
from ml.retrieval.serving_hybrid import HybridRetriever, _check_checkpoint, _load_embedding_ids, _validate_embeddings
from ml.serving_assets import FeatureSnapshot, sha256_file


def build(gold: Path, checkpoint_path: Path, fold: int, canonical: set[str]):
    catalog_path, stats_path = gold / "pois_clean.parquet", gold / f"feat_poi_stats_fold{fold}.parquet"
    snapshot = FeatureSnapshot("sweep", fold, sha256_file(catalog_path), sha256_file(stats_path))
    catalog, stats = load_poi_tables(catalog_path, stats_path, snapshot, hybrid=True)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    _check_checkpoint(checkpoint, fold)
    ids = _load_embedding_ids(gold / "poi_embedding_ids.parquet")
    vectors = np.load(gold / "poi_embeddings.npy", mmap_mode="r", allow_pickle=False)
    _validate_embeddings(vectors, len(ids), checkpoint["config"]["sem_dim"])
    regions = frozenset(catalog.loc[eligible_pois(catalog), "region_id"]) & frozenset(canonical)
    retriever = HybridRetriever("sweep", regions, catalog, stats, checkpoint, ids, vectors)
    return retriever, RecommendationRanker(catalog, stats), regions


def run(retriever, ranker, trips: pd.DataFrame, settings: dict[str, dict]) -> dict[str, pd.DataFrame]:
    out = {key: [] for key in settings}
    started = time.perf_counter()
    for i, trip in enumerate(trips.itertuples(index=False), 1):
        visited = frozenset(trip.history_pois)
        history = ranker._history(visited, trip.dest_region_id).sort_index()
        if history.empty:
            continue
        for key, rrf in settings.items():
            retriever.rrf = rrf
            rows = retriever.retrieve(trip.dest_region_id, visited, history,
                                      month=int(trip.dest_month), home_region=trip.home_region_id)
            out[key].append(pd.DataFrame({"trip_id": trip.trip_id, "poi_id": rows["poi_id"].to_numpy(),
                                          "score": rows["stage1_score"].to_numpy()}))
        if i % 250 == 0:
            print(f"{i}/{len(trips)} trips in {time.perf_counter() - started:.1f}s", flush=True)
    return {key: pd.concat(frames, ignore_index=True) for key, frames in out.items()}


def key_of(w_pop: float, w_sem: float, k_rrf: float = 40.0) -> str:
    return f"wpop{w_pop:g}_wsem{w_sem:g}_k{k_rrf:g}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["sweep", "sample"], required=True)
    parser.add_argument("--gold-dir", type=Path, required=True, help="Gold used for retrieval.")
    parser.add_argument("--eval-gold-dir", type=Path, help="Gold used for metrics and the tail set (default --gold-dir).")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True, help="Parquet whose trip_id define the test sample.")
    parser.add_argument("--n-tuning", type=int, default=1000)
    parser.add_argument("--settings", nargs="*", default=["0:0"], help="w_pop:w_sem pairs for --mode sample.")
    parser.add_argument("--fold", type=int, default=0)
    parser.add_argument("--destinations-db", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    eval_gold = args.eval_gold_dir or args.gold_dir
    from backend.destination_catalog import Catalog
    with Catalog(args.destinations_db) as destinations:
        canonical = set(destinations.region_ids())
    t0 = time.perf_counter()
    retriever, ranker, regions = build(args.gold_dir, args.checkpoint, args.fold, canonical)
    print(f"Retriever ready in {time.perf_counter() - t0:.1f}s", flush=True)
    trips = pd.read_parquet(args.gold_dir / "trips_multicity.parquet")
    sample_ids = set(pd.read_parquet(args.sample, columns=["trip_id"])["trip_id"])
    if args.mode == "sweep":
        sample_users = set(trips.loc[trips.trip_id.isin(sample_ids), "user_id"])
        pool = trips[(trips.fold == args.fold) & trips.dest_region_id.isin(regions) & ~trips.user_id.isin(sample_users)]
        chosen = pool.sample(n=min(args.n_tuning, len(pool)), random_state=42).sort_values("trip_id")
        settings = {key_of(p, s): {"w_pop": p, "w_sem": s, "k_rrf": 40.0}
                    for p, s in itertools.product([0.0, 0.1, 0.2, 0.4], [0.05, 0.25, 0.5, 1.0])}
    else:
        chosen = trips[trips.trip_id.isin(sample_ids)].sort_values("trip_id")
        settings = {}
        for item in args.settings:
            p, s = (float(x) for x in item.split(":"))
            settings[key_of(p, s)] = {"w_pop": p, "w_sem": s, "k_rrf": 40.0}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    chosen[["trip_id", "user_id", "fold"]].to_parquet(args.out_dir / f"{args.mode}_trips.parquet", index=False)
    t1 = time.perf_counter()
    preds = run(retriever, ranker, chosen, settings)
    print(f"Retrieved {len(chosen)} trips x {len(settings)} settings in {time.perf_counter() - t1:.1f}s", flush=True)
    tail = tail_pois(eval_gold, args.fold)
    rows = []
    for key, frame in preds.items():
        frame.to_parquet(args.out_dir / f"{args.mode}_{key}.parquet", index=False)
        metrics = sample_metrics(eval_gold, frame, chosen["trip_id"], args.fold, tail=tail)
        rows.append({"setting": key, **settings[key], **metrics})
        print(json.dumps(rows[-1]), flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(args.out_dir / f"{args.mode}_metrics.csv", index=False)
    if args.mode == "sweep":
        floor = table["recall_100"].max() - 0.02
        best = table[table["recall_100"] >= floor].sort_values(["tail_recall_100", "recall_100"], ascending=False).iloc[0]
        choice = {"chosen": best["setting"], "w_pop": float(best["w_pop"]), "w_sem": float(best["w_sem"]),
                  "k_rrf": 40.0, "recall_100_floor": float(floor), "n_tuning_trips": int(len(chosen))}
        (args.out_dir / "sweep_choice.json").write_text(json.dumps(choice, indent=2) + "\n")
        print(json.dumps(choice, indent=2))
    print(table[["setting", "ndcg_10", "recall_10", "recall_100", "tail_recall_100", "n_trips", "tail_trips"]].to_string(index=False))
