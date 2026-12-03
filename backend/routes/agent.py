from fastapi import APIRouter

from ..schemas.agent import FeedbackRequest, FeedbackResponse
from ..services.agent import refine
from ..services.recommendations import RecommendationServiceDep

router = APIRouter()


@router.post("/agent/feedback")
async def feedback(request: FeedbackRequest, service: RecommendationServiceDep) -> FeedbackResponse:
    return await refine(request, service)
