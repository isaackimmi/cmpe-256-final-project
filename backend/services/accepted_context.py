"""Server-authenticated, stateless accepted itinerary preferences."""
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..models import Place
from ..schemas.recommendations import RecommendationRequest

Weight = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
Position = Annotated[int, Field(ge=0)]
TOKEN_TTL = 24 * 60 * 60


class AcceptedContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    source_version: Literal["stub-v1"] = "stub-v1"
    session_id: str = Field(min_length=1, max_length=128)
    tripworld_region_id: str
    visited_place_ids: list[str]
    votes: dict[str, Literal["like", "dislike"]] = Field(max_length=100)
    weights: dict[str, Weight] = Field(max_length=100)
    liked_positions: dict[str, Position] = Field(max_length=100)
    expires_at: int


def _key() -> bytes:
    key = os.getenv("ITINERARY_SIGNING_KEY", "").encode()
    if len(key) < 32:
        raise HTTPException(503, "Itinerary signing is not configured (ITINERARY_SIGNING_KEY needs at least 32 bytes).")
    return key


def ensure_signing_configured() -> None:
    _key()


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def sign_context(context: AcceptedContext) -> str:
    payload = _encode(json.dumps(context.model_dump(), sort_keys=True, separators=(",", ":")).encode())
    signature = _encode(hmac.new(_key(), payload.encode("ascii"), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def read_context(request: RecommendationRequest, pool: list[Place], *, allow_expired: bool = False) -> AcceptedContext | None:
    token = request.accepted_context
    if token is None:
        return None
    key = _key()
    try:
        payload, signature = token.split(".")
        expected = _encode(hmac.new(key, payload.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, signature):
            raise ValueError("signature")
        raw = base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True)
        context = AcceptedContext.model_validate_json(raw)
        if (context.session_id != request.session_id
                or context.tripworld_region_id != request.tripworld_region_id
                or context.visited_place_ids != sorted(set(request.visited_place_ids))):
            raise ValueError("scope")
        by_id = {p.id: p for p in pool}
        if not context.votes.keys() <= by_id.keys():
            raise ValueError("pool")
        categories = {by_id[i].category or "Other" for i in context.votes}
        liked = {i for i, v in context.votes.items() if v == "like"}
        if (context.weights.keys() != categories or context.liked_positions.keys() != liked
                or any(position >= len(pool) for position in context.liked_positions.values())):
            raise ValueError("adjustments")
    except (ValueError, TypeError, UnicodeError):
        raise HTTPException(409, "Invalid itinerary context. Start a fresh search and generate again.") from None
    if context.expires_at <= time.time() and not allow_expired:
        raise HTTPException(409, "Your itinerary context expired. Open Build itinerary and update it again.")
    return context
