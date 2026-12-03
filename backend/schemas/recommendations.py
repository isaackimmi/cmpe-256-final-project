from typing import Annotated
from pydantic import AliasChoices, BaseModel, Field, model_validator

from ..models import Place


class Bounds(BaseModel):
    west: float = Field(ge=-180, le=180)
    east: float = Field(ge=-180, le=180)
    south: float = Field(ge=-90, le=90)
    north: float = Field(ge=-90, le=90)

    @model_validator(mode="after")
    def validate_latitudes(self):
        if self.south > self.north:
            raise ValueError("south must be at or below north")
        return self


class RecommendationRequest(BaseModel):
    tripworld_region_id: str = Field(
        validation_alias=AliasChoices("tripworld_region_id", "destination_region_id"),
        description="Use the id returned by /destinations/search.",
    )
    visited_place_ids: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(min_length=1, max_length=500)
    dest_month: Annotated[int, Field(strict=True, ge=1, le=12)] | None = Field(
        default=None, description="Travel month: 1 for January through 12 for December. Required for warm hybrid requests.")
    home_region_id: str | None = Field(default=None, min_length=1, max_length=256,
        description="Use the id returned by /home-regions/search. Required for warm hybrid requests.")
    bounds: Bounds | None = None
    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    accepted_context: str | None = Field(default=None, min_length=1, max_length=65536)


class Recommendation(Place):
    rank: int
    explanation: str


class RecommendationResponse(BaseModel):
    model_version: str
    results: list[Recommendation]
