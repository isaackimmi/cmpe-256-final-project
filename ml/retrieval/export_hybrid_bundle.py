"""Export real hybrid training candidates using the exact online retriever.

This does not train or alter the Two-Tower checkpoint. It pins its bytes, the
encoder output/ID order, and the Gold snapshot in a serving manifest. A bounded
per-fold sample supports a local demo; omit --trips-per-fold for a full export.
"""

import argparse
import json
from pathlib import Path
import shutil
import time

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch

from ml.ranking.serving import RecommendationRanker
from ml.retrieval.serving import eligible_pois, load_poi_tables
from ml.retrieval.serving_hybrid import (
    HybridRetriever, RRF_SETTINGS, _check_checkpoint, _check_rrf, _load_embedding_ids, _validate_embeddings,
)
from ml.serving_assets import FeatureSnapshot, sha256_file
import numpy as np


def export(gold: Path, checkpoint_path: Path, output: Path, *, revision: str,
           encoder: str, canonical_destinations: set[str], fold: int = 0, trips_per_fold: int | None = None,
           rrf: dict | None = None, include_trip_ids: set | None = None,
           version: str = "hybrid-two-tower-rrf-local-v1", checkpoint_retrained: bool = False):
    """Generate candidates from saved weights and the same per-request history.

    include_trip_ids fixes the exact trips of every fold they belong to; other
    folds are sampled with trips_per_fold (per-fold size cap) when given.
    """
    rrf = _check_rrf(dict(RRF_SETTINGS if rrf is None else rrf))
    output.mkdir(parents=True, exist_ok=True)
    catalog_path, stats_path = gold / "pois_clean.parquet", gold / f"feat_poi_stats_fold{fold}.parquet"
    snapshot = FeatureSnapshot(revision, fold, sha256_file(catalog_path), sha256_file(stats_path))
    catalog, stats = load_poi_tables(catalog_path, stats_path, snapshot, hybrid=True)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    _check_checkpoint(checkpoint, fold)
    embedding_path, ids_path = gold / "poi_embeddings.npy", gold / "poi_embedding_ids.parquet"
    ids = _load_embedding_ids(ids_path)
    vectors = np.load(embedding_path, mmap_mode="r", allow_pickle=False)
    _validate_embeddings(vectors, len(ids), checkpoint["config"]["sem_dim"])
    regions = frozenset(catalog.loc[eligible_pois(catalog), "region_id"]) & canonical_destinations
    if not regions:
        raise ValueError("The canonical destination catalog has no eligible model regions.")
    retriever = HybridRetriever(version, regions, catalog, stats, checkpoint, ids, vectors, rrf=rrf)
    ranker = RecommendationRanker(catalog, stats)
    trips = pd.read_parquet(gold / "trips_multicity.parquet")
    trips = trips[trips.dest_region_id.isin(regions)]
    if include_trip_ids is not None:
        fixed = trips[trips.trip_id.isin(include_trip_ids)]
        if len(fixed) != len(include_trip_ids):
            raise ValueError(f"{len(include_trip_ids) - len(fixed)} included trip IDs are not exportable trips.")
        rest = trips[~trips.fold.isin(set(fixed.fold))]
        if trips_per_fold:
            rest = pd.concat([group.sample(n=min(trips_per_fold, len(group)), random_state=42)
                              for _, group in rest.groupby("fold", sort=True)])
        trips = pd.concat([fixed, rest], ignore_index=True)
    elif trips_per_fold:
        trips = trips.groupby("fold", group_keys=False).sample(n=min(trips_per_fold, trips.groupby("fold").size().min()), random_state=42)
    trips = trips.sort_values(["fold", "trip_id"])
    candidates = gold / f"candidates_hybrid_top100_fold{fold}.parquet"
    temporary = candidates.with_suffix(".tmp.parquet")
    count, skipped, started = 0, 0, time.perf_counter()
    writer, buffer = None, []
    try:
        for i, trip in enumerate(trips.itertuples(index=False), 1):
            visited = frozenset(trip.history_pois)
            history = ranker._history(visited, trip.dest_region_id).sort_index()
            if history.empty:
                skipped += 1
                continue
            rows = retriever.retrieve(trip.dest_region_id, visited, history,
                                      month=int(trip.dest_month), home_region=trip.home_region_id)
            if rows.empty:
                skipped += 1
                continue
            # Keep canonical offline context for the ranker's existing audit.
            # Ranking training and serving feature parity is checked separately.
            for name in ("trip_id", "user_id", "fold", "dest_region_id", "dest_month", "n_history_cities", "n_history_pois"):
                rows[name] = getattr(trip, name)
            buffer.append(rows)
            count += len(rows)
            if len(buffer) >= 100:
                table = pa.Table.from_pandas(pd.concat(buffer, ignore_index=True), preserve_index=False)
                if writer is None:
                    writer = pq.ParquetWriter(temporary, table.schema, compression="zstd")
                writer.write_table(table)
                buffer.clear()
            if i % 500 == 0:
                print(f"Exported {i}/{len(trips)} trips, {count} rows in {time.perf_counter()-started:.1f}s", flush=True)
        if buffer:
            table = pa.Table.from_pandas(pd.concat(buffer, ignore_index=True), preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(temporary, table.schema, compression="zstd")
            writer.write_table(table)
        if writer is None:
            raise ValueError("No usable hybrid candidates were generated.")
    finally:
        if writer:
            writer.close()
    temporary.replace(candidates)
    copied_checkpoint = output / checkpoint_path.name
    if checkpoint_path.resolve() != copied_checkpoint.resolve():
        shutil.copyfile(checkpoint_path, copied_checkpoint)
    # Relative paths keep the directory relocatable with a matching Gold tree.
    import os
    manifest = {
        "format_version": 1, "algorithm": "two-tower-rrf-v1", "model_version": version,
        "dataset_revision": revision, "val_fold": fold,
        "poi_catalog_sha256": snapshot.poi_catalog_sha256, "poi_stats_sha256": snapshot.poi_stats_sha256,
        "encoder_version": encoder, "destinations": sorted(regions), "rrf": rrf,
        "candidates_sha256": sha256_file(candidates),
        "files": {role: {"file": os.path.relpath(path, output), "sha256": sha256_file(path)}
                  for role, path in {"checkpoint": copied_checkpoint, "embeddings": embedding_path, "embedding_ids": ids_path}.items()},
        "export": {"trips_per_fold": trips_per_fold, "seed": 42, "candidate_rows": count,
                   "skipped_empty_trips": skipped, "checkpoint_retrained": checkpoint_retrained,
                   "included_trip_ids": None if include_trip_ids is None else len(include_trip_ids),
                   "trips_per_fold_exported": {str(k): int(v) for k, v in trips.groupby("fold").size().items()},
                   "history_policy": "online-selected-usable-history", "seconds": time.perf_counter()-started},
    }
    (output / "hybrid.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest["export"], indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-dir", type=Path, default=Path("data/gold"))
    parser.add_argument("--checkpoint", type=Path, default=Path("backend/artifacts/two_tower_fold0.pt"))
    parser.add_argument("--output", type=Path, default=Path("data/hybrid-serving"))
    parser.add_argument("--dataset-revision", required=True)
    parser.add_argument("--encoder-version", required=True)
    parser.add_argument("--val-fold", type=int, default=0)
    parser.add_argument("--trips-per-fold", type=int)
    parser.add_argument("--destinations-db", type=Path)
    parser.add_argument("--w-pop", type=float, default=RRF_SETTINGS["w_pop"])
    parser.add_argument("--w-sem", type=float, default=RRF_SETTINGS["w_sem"])
    parser.add_argument("--k-rrf", type=float, default=RRF_SETTINGS["k_rrf"])
    parser.add_argument("--include-trip-ids", type=Path,
                        help="Parquet with trip_id; those trips are exported exactly for their folds.")
    parser.add_argument("--model-version", default="hybrid-two-tower-rrf-local-v1")
    parser.add_argument("--checkpoint-retrained", action="store_true")
    args = parser.parse_args()
    if args.trips_per_fold is not None and args.trips_per_fold < 1:
        parser.error("--trips-per-fold must be positive")
    from backend.destination_catalog import Catalog
    with Catalog(args.destinations_db) as destinations:
        canonical = set(destinations.region_ids())
    export(args.gold_dir, args.checkpoint, args.output, canonical_destinations=canonical, revision=args.dataset_revision,
           encoder=args.encoder_version, fold=args.val_fold, trips_per_fold=args.trips_per_fold,
           rrf={"w_pop": args.w_pop, "w_sem": args.w_sem, "k_rrf": args.k_rrf},
           include_trip_ids=None if args.include_trip_ids is None
           else set(pd.read_parquet(args.include_trip_ids, columns=["trip_id"])["trip_id"]),
           version=args.model_version, checkpoint_retrained=args.checkpoint_retrained)
