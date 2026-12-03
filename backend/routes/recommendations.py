from fastapi import APIRouter

from ..schemas.recommendations import RecommendationRequest, RecommendationResponse
from ..services.recommendations import RecommendationServiceDep

router = APIRouter()


@router.post("/recommendations")
def recommendations(request: RecommendationRequest, service: RecommendationServiceDep) -> RecommendationResponse:
    return service.recommend(request)
