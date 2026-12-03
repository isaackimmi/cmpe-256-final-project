from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from .recommendations import Recommendation, RecommendationRequest, RecommendationResponse


class Vote(BaseModel):
    place_id: str
    vote: Literal["like", "dislike"]


class FeedbackRequest(RecommendationRequest):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=128)
    current_place_ids: list[str] = Field(max_length=10)
    feedback: list[Vote] = Field(max_length=100)


class FeedbackResponse(RecommendationResponse):
    accepted_context: str
    added_place_ids: list[str]
    removed_place_ids: list[str]
    update_summary: str


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(FeedbackRequest):
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    history: list[ChatMessage] = Field(default_factory=list, max_length=12)
    # Chat plans the destination as a whole; map viewports never limit its choices.
    bounds: None = None


class PlanStop(Recommendation):
    day: int
    period: Literal["Morning", "Afternoon", "Evening"]
    description: str


class ChatResponse(FeedbackResponse):
    title: str
    message: str
    stops: list[PlanStop]
