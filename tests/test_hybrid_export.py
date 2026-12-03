"""A tiny real retriever round trip checks export/serve parity and pinned weights."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from test_online_inference import fixture_files
from ml.ranking.features import POI_DEFAULTS
from ml.serving_assets import FeatureSnapshot, sha256_file


def test_export_preserves_checkpoint_and_replays_online_candidates(fixture_files, tmp_path):
    torch = pytest.importorskip("torch")
    from ml.retrieval.two_tower import POI_NUM_COLS, LocalityTwoTower
    from ml.retrieval.export_hybrid_bundle import export
    from ml.retrieval.serving import load_poi_tables
    from ml.retrieval.serving_hybrid import HybridRetriever
    from ml.ranking.serving import RecommendationRanker

    gold, _ = fixture_files
    stats_path = gold / "feat_poi_stats_fold0.parquet"
    stats = pd.read_parquet(stats_path)
    defaults = {key: value for key, value in POI_DEFAULTS.items() if key not in stats}
    defaults["has_google_rating"] = True
    stats.assign(**defaults).to_parquet(stats_path, index=False)
    ids = pd.read_parquet(gold / "pois_clean.parquet", columns=["poi_id"])
    ids.to_parquet(gold / "poi_embedding_ids.parquet", index=False)
    np.save(gold / "poi_embeddings.npy", np.tile(np.array([1, 0, 0, 0], dtype=np.float32), (len(ids), 1)))
    vocab = ["<UNK>", "schema:Museum", "schema:Park"]
    config = {"sem_dim": 4, "n_schemas": 3, "poi_num_dim": len(POI_NUM_COLS), "ctx_num_dim": 6, "out_dim": 4}
    checkpoint = tmp_path / "original.pt"
    with torch.random.fork_rng():
        torch.manual_seed(1)
        torch.save({"config": config, "state_dict": LocalityTwoTower(**config).state_dict(),
                    "schema_vocab": vocab, "val_fold": 0,
                    "num_mean": np.zeros(len(POI_NUM_COLS), dtype=np.float32),
                    "num_std": np.ones(len(POI_NUM_COLS), dtype=np.float32)}, checkpoint)
    original_hash = sha256_file(checkpoint)
    trips = pd.DataFrame([{"trip_id": i, "user_id": i, "fold": i,
                           "dest_region_id": "Q1", "home_region_id": "Q2", "dest_month": 7,
                           "n_history_cities": 1, "n_history_pois": 1, "history_pois": ["past-park"]}
                          for i in range(5)])
    trips.to_parquet(gold / "trips_multicity.parquet", index=False)
    output = tmp_path / "hybrid"
    export(gold, checkpoint, output, revision="test-data", encoder="test-encoder", trips_per_fold=1,
           canonical_destinations={"Q1"})
    assert sha256_file(checkpoint) == sha256_file(output / "original.pt") == original_hash
    manifest_path = output / "hybrid.manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["destinations"] == ["Q1"]
    assert manifest["export"]["checkpoint_retrained"] is False
    candidates = pd.read_parquet(gold / "candidates_hybrid_top100_fold0.parquet")
    assert set(candidates.fold) == set(range(5))
    assert candidates.groupby("trip_id").size().eq(100).all()
    assert not candidates.poi_id.isin(["past-park", "closed", "noise"]).any()
    snapshot = FeatureSnapshot("test-data", 0, sha256_file(gold / "pois_clean.parquet"), sha256_file(stats_path))
    catalog, stats = load_poi_tables(gold / "pois_clean.parquet", stats_path, snapshot, hybrid=True)
    live = HybridRetriever.load(manifest_path, catalog, stats, snapshot, candidates_sha256=manifest["candidates_sha256"])
    history = RecommendationRanker(catalog, stats)._history(["past-park"], "Q1").sort_index()
    expected = live.retrieve("Q1", ["past-park"], history, month=7, home_region="Q2")
    actual = candidates[candidates.trip_id.eq(0)].reset_index(drop=True)
    pd.testing.assert_frame_equal(actual[expected.columns], expected, check_dtype=False)
