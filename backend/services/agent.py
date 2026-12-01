import asyncio
import json
import os
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, TypeAdapter

from ..schemas.agent import FeedbackRequest, FeedbackResponse
from .recommendations import build_recommendations, filter_viewport, get_candidates, rank_candidates
from .accepted_context import AcceptedContext, TOKEN_TTL, ensure_signing_configured, read_context, sign_context


class Adjustment(BaseModel):
    category: str
    weight: float = Field(ge=-1, le=1, allow_inf_nan=False)


async def interpret(votes: list[dict]) -> dict[str, float]:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Gemini feedback is not configured.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    schema = {"type": "ARRAY", "items": {"type": "OBJECT", "required": ["category", "weight"],
              "properties": {"category": {"type": "STRING"}, "weight": {"type": "NUMBER"}}}}
    prompt = ("Summarize the votes as one weight per observed category, from -1 (dislike) "
              "to 1 (like). Balance conflicting votes. Use only these categories.\n" + json.dumps(votes))
    try:
        async with asyncio.timeout(8), httpx.AsyncClient() as client:
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema}},
            )
            response.raise_for_status()
            parts = response.json()["candidates"][0]["content"]["parts"]
            items = TypeAdapter(list[Adjustment]).validate_json(parts[-1]["text"])
            weights = {item.category: item.weight for item in items}
            if len(weights) != len(items) or set(weights) != {vote["category"] for vote in votes}:
                raise ValueError("Unexpected categories")
            return weights
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(504, "Feedback timed out. Please retry.") from None
    except httpx.HTTPError:
        raise HTTPException(503, "Gemini is unavailable. Please retry.") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "Gemini returned invalid feedback. Please retry.") from None


async def refine(request: FeedbackRequest) -> FeedbackResponse:
    pool = get_candidates(request)
    by_id = {p.id: p for p in pool}
    current = request.current_place_ids
    votes = {v.place_id: v.vote for v in request.feedback}
    if (len(set(current)) != len(current) or len(votes) != len(request.feedback)
            or not (set(current) | set(votes)) <= by_id.keys()):
        raise HTTPException(422, "Duplicate or ineligible place ID.")
    # Fail before spending a provider call if accepted results cannot be signed.
    ensure_signing_configured()
    previous = read_context(request, pool, allow_expired=True)
    context = [{"place": by_id[i].name, "category": by_id[i].category or "Other", "vote": vote}
               for i, vote in votes.items()]
    weights = await interpret(context) if context else {}
    previous_order = (rank_candidates(pool, previous.votes, previous.weights, previous.liked_positions)
                      if previous else pool)
    base_positions = {p.id: n for n, p in enumerate(previous_order)}
    # Keep existing liked anchors across viewports. New likes use global positions,
    # never viewport-local ranks; previously excluded places use their catalog position.
    positions = {i: (previous.liked_positions[i] if previous and i in previous.liked_positions
                     else base_positions.get(i, next(n for n, p in enumerate(pool) if p.id == i)))
                 for i, vote in votes.items() if vote == "like"}
    accepted = AcceptedContext(session_id=request.session_id, tripworld_region_id=request.tripworld_region_id,
                               visited_place_ids=sorted(set(request.visited_place_ids)), votes=votes,
                               weights=weights, liked_positions=positions, expires_at=int(time.time()) + TOKEN_TTL)
    ordered = rank_candidates(pool, votes, weights, positions)
    visible = filter_viewport(ordered, request)[:10]
    result = build_recommendations(visible, request.visited_place_ids)
    ids = [p.id for p in visible]
    return FeedbackResponse(**result.model_dump(), accepted_context=sign_context(accepted),
                            added_place_ids=[i for i in ids if i not in current],
                            removed_place_ids=[i for i in current if i not in ids],
                            update_summary=f"{len(ids)} places in this view after generation.")
