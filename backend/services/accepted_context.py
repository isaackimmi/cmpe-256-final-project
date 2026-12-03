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

from ml.ranking.online import ScoredPool

from ..schemas.recommendations import RecommendationRequest

Weight = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
Position = Annotated[int, Field(ge=0)]
TOKEN_TTL = 24 * 60 * 60
INVALID_CONTEXT = "Invalid itinerary context. Start a fresh search and generate again."


class AcceptedContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[2]
    source_version: str
    pool_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    session_id: str = Field(min_length=1, max_length=128)
    tripworld_region_id: str
    visited_place_ids: list[str]
    dest_month: int | None = None
    home_region_id: str | None = None
    votes: dict[str, Literal["like", "dislike"]] = Field(max_length=100)
    weights: dict[str, Weight] = Field(max_length=100)
    liked_positions: dict[str, Position] = Field(max_length=100)
    planned_place_ids: list[str] = Field(default_factory=list, max_length=10)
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


def pool_digest(pool: ScoredPool) -> str:
    rows = [(p.place["id"], p.place["category"], p.stage1_rank, p.stage1_score, p.raw_model_score)
            for p in pool.candidates]
    data = json.dumps([pool.model_version, pool.retrieval_version, rows], allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def read_context(request: RecommendationRequest, *, allow_expired: bool = False) -> AcceptedContext | None:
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
                or context.visited_place_ids != sorted(set(request.visited_place_ids))
                or context.dest_month != request.dest_month
                or context.home_region_id != request.home_region_id):
            raise ValueError("scope")
    except (ValueError, TypeError, UnicodeError):
        raise HTTPException(409, INVALID_CONTEXT) from None
    if context.expires_at <= time.time() and not allow_expired:
        raise HTTPException(409, "Your itinerary context expired. Open Build itinerary and update it again.")
    return context


def validate_pool(context: AcceptedContext, pool: ScoredPool) -> None:
    if context.source_version != pool.model_version or context.pool_digest != pool_digest(pool):
        raise HTTPException(409, INVALID_CONTEXT)
    by_id = {p.place["id"]: p.place for p in pool.candidates}
    if not context.votes.keys() <= by_id.keys():
        raise HTTPException(409, INVALID_CONTEXT)
    planned = context.planned_place_ids
    if (len(planned) != len(set(planned)) or not set(planned) <= by_id.keys()
            or any(context.votes.get(i) == "dislike" for i in planned)):
        raise HTTPException(409, INVALID_CONTEXT)
    categories = {by_id[i]["category"] or "Other" for i in context.votes}
    liked = {i for i, vote in context.votes.items() if vote == "like"}
    if (context.weights.keys() != categories or context.liked_positions.keys() != liked
            or any(position >= len(by_id) for position in context.liked_positions.values())):
        raise HTTPException(409, INVALID_CONTEXT)
