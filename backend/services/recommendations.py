"""Shared model serving, feedback ordering, and viewport selection."""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from statistics import quantiles
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from ml.ranking.online import OnlineRecommender, ScoredPool, UnsupportedDestination
from ml.serving_assets import ArtifactError

from ..place_catalog import CatalogUnavailable, verify_source
from ..install_model_bundle import ACTIVE
from ..schemas.recommendations import RecommendationRequest, RecommendationResponse
from .accepted_context import AcceptedContext, read_context, validate_pool

logger = logging.getLogger(__name__)
FEEDBACK_SCORE_FRACTION = 0.25


@dataclass(frozen=True)
class RecommendationService:
    canonical_regions: frozenset[str]
    adapter: OnlineRecommender | None

    def readiness(self) -> dict:
        if self.adapter is None:
            raise HTTPException(503, "Recommendation models are unavailable. Check the configured serving bundle.")
        try:
            return {"status": "ready", **self.adapter.readiness()}
        except (ArtifactError, ValueError) as error:
            logger.error("Recommendation readiness failed: %s", error)
            raise HTTPException(503, "Recommendation model inference is unavailable.") from None

    @classmethod
    def from_environment(cls, canonical_regions: frozenset[str]) -> "RecommendationService":
        run_dir = os.getenv("TRIPWORLD_RANKER_RUN_DIR") or (str(ACTIVE / "run") if ACTIVE.is_dir() else None)
        gold_dir = os.getenv("TRIPWORLD_GOLD_DIR") or (str(ACTIVE / "gold") if ACTIVE.is_dir() else None)
        installed_hybrid = ACTIVE / "hybrid/hybrid.manifest.json"
        using_installed = not os.getenv("TRIPWORLD_RANKER_RUN_DIR") and not os.getenv("TRIPWORLD_GOLD_DIR")
        hybrid_manifest = os.getenv("TRIPWORLD_HYBRID_MANIFEST") or (
            str(installed_hybrid) if using_installed and installed_hybrid.is_file() else None)
        if not run_dir or not gold_dir:
            logger.warning("Recommendation models require TRIPWORLD_RANKER_RUN_DIR and TRIPWORLD_GOLD_DIR.")
            return cls(canonical_regions, None)

        try:
            adapter = OnlineRecommender.from_bundle(
                Path(run_dir), Path(gold_dir), canonical_regions,
                hybrid_manifest=Path(hybrid_manifest) if hybrid_manifest else None,
            )
            verify_source(Path(gold_dir) / "pois_clean.parquet")
            adapter.readiness()
        except (ArtifactError, CatalogUnavailable) as error:
            logger.error("Recommendation models unavailable: %s", error)
            return cls(canonical_regions, None)
        return cls(canonical_regions, adapter)

    def get_candidates(self, request: RecommendationRequest) -> ScoredPool:
        if request.tripworld_region_id not in self.canonical_regions:
            raise HTTPException(422, "Unknown destination")
        if self.adapter is None:
            raise HTTPException(503, "Recommendation models are unavailable. Please try again later.")
        try:
            return self.adapter.score({
                "tripworld_region_id": request.tripworld_region_id,
                "visited_place_ids": request.visited_place_ids,
                "dest_month": request.dest_month,
                "home_region_id": request.home_region_id,
            })
        except UnsupportedDestination:
            raise HTTPException(503, "Recommendations are not available for this destination yet.") from None
        except ArtifactError as error:
            logger.error("Recommendation scoring unavailable: %s", error)
            raise HTTPException(503, "Model scoring is unavailable. Please try again later.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    def prepare(self, request: RecommendationRequest, *, allow_expired: bool = False) -> tuple[ScoredPool, AcceptedContext | None]:
        context = read_context(request, allow_expired=allow_expired)
        pool = self.get_candidates(request)
        if context:
            validate_pool(context, pool)
        return pool, context

    def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        pool, context = self.prepare(request)
        return build_recommendations(pool, request, context)


def get_recommendation_service(request: Request) -> RecommendationService:
    return request.state.recommendation_service


RecommendationServiceDep = Annotated[RecommendationService, Depends(get_recommendation_service)]


def rank_candidates(pool: ScoredPool, context: AcceptedContext) -> list[str]:
    """Apply bounded feedback in the active model's score scale, then anchor likes.

    Use the interquartile spread (or range for a degenerate spread) instead of
    fixture offsets. Cold-history pools use their retrieval scores.
    Equal-score pools use feedback only to break otherwise identical scores.
    """
    if context.planned_place_ids:
        return context.planned_place_ids
    base_positions = {item.place["id"]: i for i, item in enumerate(pool.candidates)}
    if not context.votes and not context.weights:
        return list(base_positions)
    scores = {item.place["id"]: (item.raw_model_score if item.raw_model_score is not None else item.stage1_score)
              for item in pool.candidates}
    values = list(scores.values())
    if not values:
        return []
    low, _, high = quantiles(values, n=4, method="inclusive") if len(values) > 1 else (values[0],) * 3
    spread = high - low or max(values) - min(values) or 1.0
    baseline = min(values)
    priorities = {}
    for item in pool.candidates:
        poi_id = item.place["id"]
        if context.votes.get(poi_id) == "dislike":
            continue
        weight = context.weights.get(item.place["category"] or "Other", 0)
        priorities[poi_id] = (scores[poi_id] - baseline) / spread + FEEDBACK_SCORE_FRACTION * weight

    anchors = context.liked_positions
    ordered = sorted(priorities.keys() - anchors.keys(), key=lambda i: (-priorities[i], base_positions[i]))
    last_position = -1
    for poi_id in sorted(anchors, key=lambda i: (anchors[i], base_positions[i])):
        last_position = min(max(anchors[poi_id], last_position + 1), len(ordered))
        ordered.insert(last_position, poi_id)
    return ordered


def build_recommendations(
    pool: ScoredPool, request: RecommendationRequest, context: AcceptedContext | None,
) -> RecommendationResponse:
    order = rank_candidates(pool, context) if context else None
    bounds = request.bounds.model_dump() if request.bounds else None
    return RecommendationResponse.model_validate(pool.select(bounds, ordered_ids=order))
