"""Candidate, ranking and viewport boundaries shared by browsing and generation."""

from fastapi import HTTPException

from ..catalog import places
from ..destination_catalog import Catalog
from ..models import Place
from ..schemas.recommendations import Recommendation, RecommendationRequest, RecommendationResponse
from .accepted_context import read_context


def get_candidates(request: RecommendationRequest) -> list[Place]:
    # Validate real destination IDs before selecting the temporary sample pool.
    with Catalog() as catalog:
        destination = catalog.get_destination(request.tripworld_region_id)
    if destination is None:
        raise HTTPException(status_code=422, detail="Unknown destination")
    visited = set(request.visited_place_ids)
    if visited.difference(item.id for item in places):
        raise HTTPException(status_code=422, detail="Unknown past place")
    if request.tripworld_region_id not in {item.tripworld_region_id for item in places}:
        raise HTTPException(status_code=503, detail="Recommendations are not available for this destination yet.")
    return [item for item in places
            if item.tripworld_region_id == request.tripworld_region_id
            and item.id not in visited]


def filter_viewport(candidates: list[Place], request: RecommendationRequest) -> list[Place]:
    return [p for p in candidates if request.bounds is None or request.bounds.contains(p)]


def rank_candidates(pool: list[Place], votes: dict[str, str] | None = None,
                    weights: dict[str, float] | None = None,
                    liked_positions: dict[str, int] | None = None) -> list[Place]:
    """Use only server-validated adjustments; filter bounds and limit afterward."""
    votes, weights, liked_positions = votes or {}, weights or {}, liked_positions or {}
    eligible = [p for p in pool if votes.get(p.id) != "dislike"]
    eligible.sort(key=lambda p: -weights.get(p.category or "Other", 0))
    by_id = {p.id: p for p in eligible}
    liked = sorted((i for i in liked_positions if votes.get(i) == "like" and i in by_id),
                   key=lambda i: liked_positions[i])
    ordered = [p for p in eligible if p.id not in liked]
    for i in liked:
        ordered.insert(min(liked_positions[i], len(ordered)), by_id[i])
    return ordered


def build_recommendations(candidates: list[Place], visited_place_ids: list[str]) -> RecommendationResponse:
    # Temporary stub: format sample places and their canned explanations.
    visited = set(visited_place_ids)
    past_by_category = {place.category: place for place in places if place.id in visited}

    def explanation(place: Place) -> str:
        past = past_by_category.get(place.category)
        if past and place.category:
            return f"Sample result: you visited {past.name}. Both places are in the {place.category.lower()} category."
        return f"Sample result: a different kind of stop to explore in {place.locality or 'this destination'}."

    return RecommendationResponse(results=[
        Recommendation(**item.model_dump(), rank=rank, explanation=explanation(item))
        for rank, item in enumerate(candidates, start=1)
    ])


def recommend(request: RecommendationRequest) -> RecommendationResponse:
    # TODO(model-serving): Replace fixture retrieval/base scores here, retaining context and viewport handling.
    pool = get_candidates(request)
    context = read_context(request, pool)
    ordered = (rank_candidates(pool, context.votes, context.weights, context.liked_positions)
               if context else pool)
    return build_recommendations(filter_viewport(ordered, request)[:10], request.visited_place_ids)
