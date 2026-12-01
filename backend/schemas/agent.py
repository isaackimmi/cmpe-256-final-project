from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from .recommendations import RecommendationRequest, RecommendationResponse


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
