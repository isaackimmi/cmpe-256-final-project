"""Startup-loaded retrieval and ranking shared by online recommendation callers."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
import json
import math
from pathlib import Path
import pickle
import re
from threading import Lock
from types import MappingProxyType
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from lightgbm.basic import LightGBMError

from ml.config import DEFAULT_TOP_K
from ml.ranking.features import OPTIONAL_FEATURES, POI_DEFAULTS, feature_paths
from ml.ranking.inference import MODEL_FORMAT_VERSION, load_ranker, model_feature_fold, predict_scores
from ml.ranking.serving import RecommendationRanker, _bounds_mask, _local_explanations, _place_record
from ml.retrieval.serving import PopularityRetriever, load_poi_tables
from ml.serving_assets import ArtifactError, FeatureSnapshot, read_manifest, verify_hash

if TYPE_CHECKING:
    from ml.retrieval.serving_hybrid import HybridRetriever


class UnsupportedDestination(ValueError):
    """A known destination has no coverage in the active serving bundle."""


# Optional long-tail reordering stored beside a run bundle (rerank.json). Matches
# scripts/rerank_sweep.py: z-scores are taken over the request's scored pool.
RERANK_FILE = "rerank.json"
POPULARITY_PENALTY_FORMULA = "z_trip(score) - beta * z_trip(log1p(train_tourist_visits))"


def _read_popularity_penalty(run_dir: Path) -> float:
    path = run_dir / RERANK_FILE
    if not path.exists():
        return 0.0
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        beta = config["popularity_penalty_beta"]
        formula = config["formula"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ArtifactError(f"Cannot read {path}: {error}") from error
    if formula != POPULARITY_PENALTY_FORMULA:
        raise ArtifactError(f"{path} uses an unsupported rerank formula.")
    if type(beta) not in (int, float) or not math.isfinite(beta) or not 0 <= beta <= 2:
        raise ArtifactError("popularity_penalty_beta must be a finite number from 0 to 2.")
    return float(beta)


def _pool_z(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    std = values.std()  # population std (ddof=0), as in the offline sweep
    return (values - values.mean()) / std if std > 0 else np.zeros_like(values)


@dataclass(frozen=True)
class ScoredCandidate:
    place: Mapping[str, object]
    stage1_rank: int
    stage1_score: float
    raw_model_score: float | None
    explanation: str


@dataclass(frozen=True)
class ScoredPool:
    """Base order and hydrated POIs, available before any viewport or feedback rules."""

    model_version: str
    retrieval_version: str
    candidates: tuple[ScoredCandidate, ...]

    def select(self, bounds: Mapping[str, float] | None = None, *, ordered_ids: Sequence[str] | None = None) -> dict:
        """Project up to ten results. A caller may first order or exclude eligible POI IDs."""
        candidates = self.candidates
        if ordered_ids is not None:
            by_id = {item.place["id"]: item for item in candidates}
            if (not isinstance(ordered_ids, Sequence) or isinstance(ordered_ids, str)
                    or not all(isinstance(item, str) for item in ordered_ids)
                    or len(set(ordered_ids)) != len(ordered_ids) or not set(ordered_ids) <= by_id.keys()):
                raise ValueError("The adjusted order must contain unique POI IDs from the scored pool.")
            candidates = tuple(by_id[poi_id] for poi_id in ordered_ids)
        points = pd.DataFrame({"lat": [item.place["lat"] for item in candidates],
                               "lon": [item.place["lng"] for item in candidates]})
        visible = [item for item, keep in zip(candidates, _bounds_mask(points, bounds), strict=True) if keep][:10]
        return {"model_version": self.model_version, "results": [
            {**item.place, "rank": rank, "explanation": item.explanation}
            for rank, item in enumerate(visible, start=1)
        ]}


def _read_ranker_bundle(run_dir: Path) -> dict:
    manifest = read_manifest(run_dir / "manifest.json")
    model_path = run_dir / "ranker.joblib"
    try:
        verify_hash(model_path, manifest["outputs"]["ranker.joblib"])
        artifact = load_ranker(model_path)
        fields = ("features", "model_version", "format_version", "candidate_schema_version", "preprocessing",
                  "evaluation", "training", "dataset_revision", "inputs")
        if any(manifest.get(field) != artifact.get(field) for field in fields):
            raise ArtifactError("The Stage 2 model metadata differs from its run manifest.")
        if type(artifact["format_version"]) is not int or artifact["format_version"] != MODEL_FORMAT_VERSION:
            raise ArtifactError("Online scoring needs a current-format Stage 2 artifact.")
        if not isinstance(artifact["model_version"], str) or not artifact["model_version"].strip():
            raise ArtifactError("The Stage 2 bundle must name its model version.")
        if artifact["model"].get_params()["objective"] != "lambdarank":
            raise ArtifactError("Online scoring expects a trained LightGBM LambdaRank model.")
        return artifact
    except ArtifactError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, ImportError,
            pickle.UnpicklingError, LightGBMError) as error:
        raise ArtifactError(f"Cannot load Stage 2 bundle {run_dir}: {error}") from error


class OnlineRecommender:
    """Load once per process, then call score or recommend for individual requests."""

    def readiness(self) -> dict:
        # Exercise the actual prediction path, not just the presence of a pickle.
        # No provider call or mutable user session is involved.
        pool = self.score(self._readiness_request)
        if not pool.candidates or pool.model_version != self._artifact["model_version"]:
            raise ArtifactError("The readiness probe did not exercise the trained ranker.")
        status = {"model_version": pool.model_version,
                  "retrieval_version": (self._hybrid or self._popularity).version,
                  "supported_destinations": len(self.supported_destinations)}
        if self._popularity_penalty_beta:
            status["popularity_penalty_beta"] = self._popularity_penalty_beta
        return status

    @classmethod
    def from_bundle(
        cls, run_dir: Path, gold_dir: Path, canonical_destinations: Collection[str], *,
        hybrid_manifest: Path | None = None,
    ) -> OnlineRecommender:
        """Load the trainer's run bundle and the exact feature snapshot from a trusted release."""
        run_dir = Path(run_dir)
        artifact = _read_ranker_bundle(run_dir)
        popularity_penalty_beta = _read_popularity_penalty(run_dir)
        try:
            revision = artifact["dataset_revision"]
            if not isinstance(revision, str) or not revision.strip():
                raise ArtifactError("The Stage 2 bundle must name its dataset revision.")
            fold = model_feature_fold(artifact)
            inputs = artifact["inputs"]
            snapshot = FeatureSnapshot(revision, fold, inputs["poi_catalog"]["sha256"], inputs["poi_stats"]["sha256"])
            mode = artifact["training"]["retrieval_mode"]
            if mode not in ("popularity", "hybrid") or (mode == "popularity" and set(artifact["features"]) & set(OPTIONAL_FEATURES)):
                raise ArtifactError("The Stage 2 feature schema is incompatible with its declared retrieval mode.")
            if (mode == "hybrid") != (hybrid_manifest is not None):
                raise ArtifactError("A hybrid manifest is required exactly when the Stage 2 bundle was trained on hybrid retrieval.")

            paths = feature_paths(Path(gold_dir), fold)
            catalog, stats = load_poi_tables(
                paths["poi_catalog"], paths["poi_stats"], snapshot,
                ranker_stats=set(artifact["features"]) & POI_DEFAULTS.keys(), hybrid=mode == "hybrid",
            )
            hybrid = None
            if hybrid_manifest is not None:
                from ml.retrieval.serving_hybrid import HybridRetriever

                candidates_hash = inputs["candidates"]["sha256"]
                if not isinstance(candidates_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", candidates_hash):
                    raise ArtifactError("The Stage 2 bundle is missing its hybrid training candidate checksum.")
                hybrid = HybridRetriever.load(hybrid_manifest, catalog, stats, snapshot,
                                              candidates_sha256=candidates_hash)
            return cls(catalog, stats, artifact, canonical_destinations, hybrid=hybrid,
                       popularity_penalty_beta=popularity_penalty_beta)
        except ArtifactError:
            raise
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError) as error:
            raise ArtifactError(f"Cannot initialize online recommendation bundle {run_dir}: {error}") from error

    def __init__(
        self, catalog: pd.DataFrame, stats: pd.DataFrame, artifact: dict,
        canonical_destinations: Collection[str], *, hybrid: HybridRetriever | None,
        popularity_penalty_beta: float = 0.0,
    ):
        self._popularity_penalty_beta = float(popularity_penalty_beta)
        if (not canonical_destinations or isinstance(canonical_destinations, (str, bytes, Mapping))
                or not all(isinstance(region, str) and region.strip() for region in canonical_destinations)):
            raise ArtifactError("Supply the canonical destination IDs from the destination catalog.")
        self._canonical = frozenset(canonical_destinations)
        self._home_regions = self._canonical | frozenset(catalog["region_id"].dropna())
        # Home regions can be present in POIs/history without being trip destinations.
        labels = catalog[["region_id"]].assign(
            city_name=catalog["city_name"] if "city_name" in catalog else None,
            country_name=catalog["country_name"] if "country_name" in catalog else None,
        ).dropna(subset=["region_id"]).drop_duplicates("region_id")
        self.home_regions = tuple(
            {"id": row.region_id,
             "name": str(row.city_name).strip() if pd.notna(row.city_name) and str(row.city_name).strip() else row.region_id,
             "country": str(row.country_name) if pd.notna(row.country_name) else None}
            for row in labels.itertuples(index=False) if row.region_id.strip()
        )
        self._ranker = RecommendationRanker(catalog, stats, artifact)
        self._artifact = artifact
        self._features = tuple(artifact["features"])
        self._popularity = PopularityRetriever(catalog, stats)
        self._hybrid = hybrid
        self.supported_destinations = (hybrid or self._popularity).destinations & self._canonical
        if not self.supported_destinations or (hybrid and hybrid.destinations - self._canonical):
            raise ArtifactError("The serving bundle's destination coverage is incompatible with the canonical catalog.")
        self._model_lock = Lock()
        destination = sorted(self.supported_destinations)[0]
        history = self._ranker._catalog
        usable = (history["region_id"].ne(destination) & history["is_recommendable"].eq(True)
                  & ~history["is_noise"].eq(True)
                  & history["venue_schema"].notna())
        ids = history.index[usable.fillna(False)][:1].tolist()
        self._readiness_request = {"tripworld_region_id": destination, "visited_place_ids": ids}
        if self.required_warm_request_fields:
            if not ids:
                raise ArtifactError("No usable history is available for the trained readiness probe.")
            # Probe with valid context so readiness exercises the hybrid path.
            self._readiness_request.update(dest_month=6, home_region_id=history.loc[ids[0], "region_id"])

    @property
    def required_warm_request_fields(self) -> tuple[str, ...]:
        """Inputs a caller must collect to use this bundle with usable history."""
        if self._hybrid is not None:
            return ("dest_month", "home_region_id")
        return tuple(field for field, feature in (
            ("dest_month", "dest_month"), ("home_region_id", "user_prior_travel_cat_visits"),
        ) if feature in self._features)

    def _request(self, request: Mapping[str, object]) -> tuple[str, frozenset[str], int | None, str | None]:
        if not isinstance(request, Mapping):
            raise ValueError("Request must be an object.")
        destination = request.get("tripworld_region_id", request.get("destination_region_id"))
        if not isinstance(destination, str) or destination not in self._canonical:
            raise ValueError("Unknown destination.")
        ids = request.get("visited_place_ids", ())
        if (not isinstance(ids, Collection) or isinstance(ids, (str, bytes, Mapping))
                or not all(isinstance(poi_id, str) and poi_id.strip() for poi_id in ids)):
            raise ValueError("visited_place_ids must be a collection of nonblank POI IDs.")
        visited = frozenset(ids)
        if (self._ranker._catalog.index.get_indexer(list(visited)) < 0).any():
            raise ValueError("Unknown past place.")
        if destination not in self.supported_destinations:
            raise UnsupportedDestination(f"The serving bundle does not cover destination {destination}.")
        month = request.get("dest_month")
        if month is not None and (type(month) is not int or not 1 <= month <= 12):
            raise ValueError("dest_month must be an integer from 1 to 12.")
        home = request.get("home_region_id")
        if home is not None and (not isinstance(home, str) or home not in self._home_regions):
            raise ValueError("Unknown home region.")
        return destination, visited, month, home

    def score(self, request: Mapping[str, object]) -> ScoredPool:
        """Retrieve and score a full eligible pool from the visitor's own place IDs."""
        destination, visited, month, home = self._request(request)
        history = self._ranker._history(visited, destination).sort_index()
        warm = not history.empty
        hybrid = self._hybrid if warm else None
        if warm:
            supplied = {"dest_month": month, "home_region_id": home}
            for field in self.required_warm_request_fields:
                if supplied[field] is None:
                    raise ValueError(f"The loaded models require {field} for requests with usable history.")

        if hybrid:
            assert month is not None and home is not None  # Required above for warm hybrid retrieval.
            candidates = hybrid.retrieve(destination, visited, history, month=month, home_region=home)
        else:
            candidates = self._popularity.retrieve(destination, visited)
        retrieval_version = (hybrid or self._popularity).version
        model_version = self._artifact["model_version"] if warm else retrieval_version
        places, retrieval = self._ranker._eligible_rows(candidates, destination, visited)
        if len(candidates) != len(retrieval) or len(retrieval) > DEFAULT_TOP_K:
            raise ArtifactError("Stage 1 returned duplicate or ineligible candidates, or exceeded the top-100 budget.")
        if retrieval.empty:
            return ScoredPool(model_version, retrieval_version, ())
        if retrieval[["stage1_rank", "stage1_score"]].isna().any().any():
            raise ArtifactError("Stage 1 must provide finite scores and positive integral ranks.")

        explanations = {}
        if warm:
            features = list(self._features)
            matrix = self._ranker._feature_rows(places, retrieval, history, month, home)[features]
            if (tuple(matrix.columns) != self._features or not matrix.dtypes.eq(np.dtype("float32")).all()
                    or np.isinf(matrix.to_numpy()).any()):
                raise ArtifactError("Request features do not match the Stage 2 float32 schema.")
            with self._model_lock:
                try:
                    scores = predict_scores(self._artifact["model"], matrix, features)
                    explanations = _local_explanations(self._artifact, matrix)
                except (ValueError, LightGBMError) as error:
                    raise ArtifactError(f"Stage 2 scoring failed: {error}") from error
            order = scores
            if self._popularity_penalty_beta:
                visits = self._ranker._stats["train_tourist_visits"].reindex(retrieval.index).fillna(0).to_numpy()
                order = _pool_z(scores) - self._popularity_penalty_beta * _pool_z(np.log1p(visits))
            # raw_model_score stays the ranker's own output; only the order uses the penalty.
            ranked = retrieval.assign(raw_model_score=scores, _order=order).sort_values(
                ["_order", "poi_id"], ascending=[False, True],
            )
        else:
            ranked = retrieval.assign(raw_model_score=None).sort_values(
                ["stage1_score", "poi_id"], ascending=[False, True],
            )
        pool = tuple(ScoredCandidate(
            place=MappingProxyType(_place_record(poi_id, places.loc[poi_id])), stage1_rank=int(row.stage1_rank),
            stage1_score=float(row.stage1_score), raw_model_score=row.raw_model_score,
            explanation=explanations.get(poi_id, "Selected from places in this destination."),
        ) for poi_id, row in zip(ranked.index, ranked.itertuples(index=False), strict=True))
        return ScoredPool(model_version, retrieval_version, pool)

    def recommend(self, request: Mapping[str, object]) -> dict:
        """Return the existing planner result shape using the optional request bounds."""
        return self.score(request).select(request.get("bounds"))
