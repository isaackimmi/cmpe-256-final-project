from fastapi import APIRouter

from ..schemas.agent import ChatRequest, ChatResponse, FeedbackRequest, FeedbackResponse
from ..services.agent import refine
from ..services.chat import chat
from ..services.recommendations import RecommendationServiceDep

router = APIRouter()


@router.post("/agent/feedback")
async def feedback(request: FeedbackRequest, service: RecommendationServiceDep) -> FeedbackResponse:
    return await refine(request, service)


@router.post("/agent/chat")
async def planner_chat(request: ChatRequest, service: RecommendationServiceDep) -> ChatResponse:
    return await chat(request, service)
