"""Request-time use of the frozen Two-Tower and hybrid RRF retriever."""

from collections.abc import Collection
from pathlib import Path
import pickle

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch

from ml.config import DEFAULT_TOP_K
from ml.retrieval.hybrid_retriever import _hybrid_rrf_city_batch, compute_multi_interest_for_city
from ml.retrieval.serving import CANDIDATE_COLUMNS, eligible_pois, rank_city_popularity
from ml.retrieval.two_tower import (
    POI_NUM_COLS,
    LocalityTwoTower,
    build_poi_workspace,
    encode_all_rec_pois_for_faiss,
    normalize_history_features,
    query_context,
)
from ml.serving_assets import ArtifactError, FeatureSnapshot, read_manifest, verify_hash


RRF_SETTINGS = {"w_pop": 0.40, "w_sem": 0.05, "k_rrf": 40.0}


def _check_rrf(rrf) -> dict:
    """Accept only the three RRF weights as finite numbers (nonnegative weights, positive k)."""
    if not isinstance(rrf, dict) or set(rrf) != set(RRF_SETTINGS):
        raise ArtifactError("Unsupported hybrid RRF settings.")
    values = {name: rrf[name] for name in RRF_SETTINGS}
    if (not all(type(v) in (int, float) and np.isfinite(v) for v in values.values())
            or values["w_pop"] < 0 or values["w_sem"] < 0 or values["k_rrf"] <= 0):
        raise ArtifactError("Unsupported hybrid RRF settings.")
    return {name: float(value) for name, value in values.items()}


def _load_embedding_ids(path: Path) -> pd.Index:
    schema = pq.read_schema(path)
    if "poi_id" not in schema.names or not (pa.types.is_string(schema.field("poi_id").type)
                                            or pa.types.is_large_string(schema.field("poi_id").type)):
        raise ArtifactError("The embedding ID table must contain a string poi_id column.")
    ids = pd.Index(pd.read_parquet(path, columns=["poi_id"])["poi_id"])
    if ids.empty or not ids.is_unique or ids.hasnans or (ids.str.strip() == "").any():
        raise ArtifactError("The embedding ID table must contain unique, nonblank POI IDs.")
    return ids


def _validate_embeddings(embeddings: np.ndarray, n_ids: int, dimension: int) -> None:
    if embeddings.dtype != np.float32 or embeddings.shape != (n_ids, dimension):
        raise ArtifactError("Embedding rows, dimension, or float32 dtype do not match the ID map and checkpoint.")
    for start in range(0, n_ids, 8192):
        norms = np.linalg.norm(embeddings[start : start + 8192], axis=1)
        if not np.allclose(norms, 1, rtol=0, atol=0.001):
            raise ArtifactError("POI embeddings must be finite, unit-normalized vectors.")


def _check_checkpoint(checkpoint: dict, fold: int) -> None:
    dims = checkpoint["config"]
    vocab = checkpoint["schema_vocab"]
    if type(checkpoint["val_fold"]) is not int or checkpoint["val_fold"] != fold:
        raise ArtifactError("The Two-Tower checkpoint fold does not match the serving snapshot.")
    if dims["poi_num_dim"] != len(POI_NUM_COLS) or dims["ctx_num_dim"] != 6:
        raise ArtifactError("The Two-Tower checkpoint does not match the item and query feature schema.")
    if (not isinstance(vocab, list) or not vocab or vocab[0] != "<UNK>"
            or len(vocab) != dims["n_schemas"] or len(set(vocab)) != len(vocab)
            or not all(isinstance(value, str) and value for value in vocab)):
        raise ArtifactError("The Two-Tower category vocabulary is invalid.")
    for name in ("num_mean", "num_std"):
        vector = checkpoint[name]
        if (not isinstance(vector, np.ndarray) or vector.dtype != np.float32
                or vector.shape != (len(POI_NUM_COLS),) or not np.isfinite(vector).all()):
            raise ArtifactError(f"The Two-Tower {name} does not match the float32 item feature schema.")
    if (checkpoint["num_std"] <= 0).any():
        raise ArtifactError("The Two-Tower feature standard deviations must be positive.")


class HybridRetriever:
    """Hold the checked model and an exact in-memory item index for each served region."""

    @classmethod
    def load(
        cls, manifest_path: Path, catalog: pd.DataFrame, poi_stats: pd.DataFrame, snapshot: FeatureSnapshot,
        *, candidates_sha256: str | None = None,
    ) -> "HybridRetriever":
        manifest_path = Path(manifest_path)
        manifest = read_manifest(manifest_path)
        try:
            version = manifest["model_version"]
            if (type(manifest.get("format_version")) is not int or manifest["format_version"] != 1
                    or manifest.get("algorithm") != "two-tower-rrf-v1"
                    or not isinstance(version, str) or not version.strip()):
                raise ArtifactError("Unsupported hybrid manifest version, algorithm, or RRF settings.")
            rrf = _check_rrf(manifest.get("rrf"))
            if (manifest["dataset_revision"] != snapshot.dataset_revision
                    or type(manifest["val_fold"]) is not int or manifest["val_fold"] != snapshot.fold
                    or manifest["poi_catalog_sha256"] != snapshot.poi_catalog_sha256
                    or manifest["poi_stats_sha256"] != snapshot.poi_stats_sha256):
                raise ArtifactError("The hybrid assets do not match the catalog, POI statistics, dataset, or fold.")
            if candidates_sha256 is not None and manifest.get("candidates_sha256") != candidates_sha256:
                raise ArtifactError("The hybrid assets do not match the Stage 2 training candidate export.")
            if not isinstance(manifest["encoder_version"], str) or not manifest["encoder_version"].strip():
                raise ArtifactError("The hybrid manifest must name the encoder version.")
            regions = manifest["destinations"]
            if not isinstance(regions, list) or not regions or not all(isinstance(r, str) and r.strip() for r in regions):
                raise ArtifactError("The hybrid manifest must list its supported canonical destinations.")
            destinations = frozenset(regions)
            paths = {}
            for role in ("checkpoint", "embeddings", "embedding_ids"):
                entry = manifest["files"][role]
                path = manifest_path.parent / entry["file"]
                verify_hash(path, entry["sha256"])
                paths[role] = path
            # The tracked checkpoint contains NumPy metadata. Verify its trusted manifest before loading.
            checkpoint = torch.load(paths["checkpoint"], map_location="cpu", weights_only=False)
            _check_checkpoint(checkpoint, snapshot.fold)
            ids = _load_embedding_ids(paths["embedding_ids"])
            embeddings = np.load(paths["embeddings"], allow_pickle=False, mmap_mode="r")
            _validate_embeddings(embeddings, len(ids), checkpoint["config"]["sem_dim"])
            return cls(version, destinations, catalog, poi_stats, checkpoint, ids, embeddings, rrf=rrf)
        except ArtifactError:
            raise
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, EOFError, ImportError,
                AttributeError, pickle.UnpicklingError) as error:
            raise ArtifactError(f"Cannot load hybrid assets from {manifest_path}: {error}") from error

    def __init__(
        self, version: str, destinations: frozenset[str], catalog: pd.DataFrame, poi_stats: pd.DataFrame,
        checkpoint: dict, ids: pd.Index, embeddings: np.ndarray, *, rrf: dict | None = None,
    ):
        self.rrf = _check_rrf(dict(RRF_SETTINGS if rrf is None else rrf))
        if not ids.isin(catalog["poi_id"]).all():
            raise ArtifactError("The embedding ID table contains POIs outside the serving catalog.")
        eligible = eligible_pois(catalog) & catalog["region_id"].isin(destinations)
        city_pois = catalog.loc[eligible]
        if destinations != frozenset(city_pois["region_id"]) or not city_pois["poi_id"].isin(ids).all():
            raise ArtifactError("The hybrid assets do not cover every eligible POI in their declared destinations.")
        popularity = rank_city_popularity(city_pois, poi_stats, hybrid=True)
        self._popular_ids = {region: group["poi_id"].to_numpy(copy=True)
                             for region, group in popularity.groupby("dest_region_id", sort=False)}
        tower_stats = catalog[["poi_id", "region_id", "venue_schema"]].assign(is_recommendable=eligible).merge(
            poi_stats, on="poi_id", how="left", validate="one_to_one",
        )
        self._workspace = build_poi_workspace(
            ids.to_numpy(), embeddings, tower_stats, schema_vocab=checkpoint["schema_vocab"],
            num_mean=checkpoint["num_mean"], num_std=checkpoint["num_std"], build_sampler=False,
        )
        self._model = LocalityTwoTower(**checkpoint["config"]).eval()
        self._model.load_state_dict(checkpoint["state_dict"], strict=True)
        self._item_vectors = encode_all_rec_pois_for_faiss(self._model, self._workspace, "cpu")
        if not np.isfinite(self._item_vectors).all():
            raise ArtifactError("The Two-Tower checkpoint produced nonfinite POI vectors.")
        self._item_vectors.setflags(write=False)
        for array in (self._workspace.city_affordance, self._workspace.city_total_pois, self._workspace.rec_all_idx,
                      self._workspace.rec_poi_ids, self._workspace.city_offset, self._workspace.city_len):
            array.setflags(write=False)
        self._embed_lookup = {pid: i for i, pid in enumerate(ids)}
        self.destinations = destinations
        self.version = version

    @torch.inference_mode()
    def _query(self, city: int, history: pd.DataFrame, month: int, home_region: str) -> tuple[np.ndarray, np.ndarray]:
        ws = self._workspace
        try:
            vectors = ws.all_poi_embs[[self._embed_lookup[poi_id] for poi_id in history.index]]
        except KeyError as error:
            raise ArtifactError("The hybrid bundle lacks embeddings for selected history POIs.") from error
        travel = history["region_id"].ne(home_region).to_numpy(dtype=bool)
        category_ids = history["venue_schema"].map(ws.schema_to_id).fillna(0).to_numpy(dtype=np.int64)
        categories = np.zeros((1, len(ws.schema_vocab)), dtype=np.float32)
        np.add.at(categories[0], category_ids, np.where(travel, 2.0, 1.0))
        has_travel = np.array([travel.any()])
        all_history, travel_history, profile = normalize_history_features(
            vectors.sum(axis=0, keepdims=True), vectors[travel].sum(axis=0, keepdims=True), categories, has_travel,
        )
        context = query_context(
            np.array([month], dtype=np.float32), np.array([history["region_id"].nunique()], dtype=np.float32),
            np.array([len(history)], dtype=np.float32), has_travel, ws.city_total_pois[[city]],
        )
        tensors = [torch.from_numpy(array.astype(np.float32)) for array in (
            all_history, travel_history, profile, ws.city_affordance[[city]], context,
        )]
        return self._model.faiss_user_vectors(*tensors).numpy(), all_history

    def retrieve(
        self, destination: str, visited: Collection[str], history: pd.DataFrame, *, month: int, home_region: str,
    ) -> pd.DataFrame:
        """Return the actual hybrid candidate rows for one resolved history."""
        if history.empty:
            raise ValueError("Hybrid retrieval needs usable history.")
        if type(month) is not int or not 1 <= month <= 12 or not isinstance(home_region, str) or not home_region.strip():
            raise ValueError("Hybrid retrieval needs a valid month and an explicit canonical home region.")
        ws = self._workspace
        city = ws.city_to_id[destination]
        start, length = ws.city_offset[city], ws.city_len[city]
        city_rows = np.arange(start, start + length)
        city_rows = city_rows[~pd.Index(ws.rec_poi_ids[city_rows]).isin(visited)]
        if not len(city_rows):
            return pd.DataFrame(columns=CANDIDATE_COLUMNS)
        poi_ids = pd.Index(ws.rec_poi_ids[city_rows])
        popularity = poi_ids.get_indexer(self._popular_ids[destination])
        popularity = popularity[popularity >= 0][:DEFAULT_TOP_K]
        candidate_embeddings = ws.all_poi_embs[ws.rec_all_idx[city_rows]]
        query, pooled_history = self._query(city, history, month, home_region)
        indices, rrf, tower, mean = _hybrid_rrf_city_batch(
            query, pooled_history, self._item_vectors[city_rows], candidate_embeddings, popularity,
            top_k=DEFAULT_TOP_K, device="cpu", **self.rrf,
        )
        maximum, top3 = compute_multi_interest_for_city(
            indices, candidate_embeddings, [history.index], ws.all_poi_embs, self._embed_lookup,
        )
        if not all(np.isfinite(scores).all() for scores in (rrf, tower, mean, maximum, top3)):
            raise ArtifactError("Hybrid retrieval produced nonfinite scores.")
        return pd.DataFrame({
            "poi_id": poi_ids.take(indices[0]), "dest_region_id": destination,
            "stage1_score": rrf[0], "stage1_rank": np.arange(1, indices.shape[1] + 1),
            "two_tower_score": tower[0], "sem_sim_mean": mean[0], "sem_sim_max": maximum[0], "sem_sim_top3": top3[0],
        })
