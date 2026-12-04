import asyncio
import json
import os
import time

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, TypeAdapter
from starlette.concurrency import run_in_threadpool

from ..schemas.agent import FeedbackRequest, FeedbackResponse
from .accepted_context import AcceptedContext, TOKEN_TTL, ensure_signing_configured, pool_digest, sign_context
from .recommendations import RecommendationService, build_recommendations, rank_candidates
from .provider_errors import provider_error


class Adjustment(BaseModel):
    category: str
    weight: float = Field(ge=-1, le=1, allow_inf_nan=False)


class Adjustments(BaseModel):
    adjustments: list[Adjustment]


PROMPT = ("Summarize the votes as one weight per observed category, from -1 (dislike) "
          "to 1 (like). Balance conflicting votes. Use only these categories.\n")


def gemini_request(prompt: str):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Gemini feedback is not configured.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    schema = {"type": "ARRAY", "items": {"type": "OBJECT", "required": ["category", "weight"],
              "properties": {"category": {"type": "STRING"}, "weight": {"type": "NUMBER"}}}}
    request = dict(
        url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema}},
    )

    def parse(data):
        return TypeAdapter(list[Adjustment]).validate_json(data["candidates"][0]["content"]["parts"][-1]["text"])
    return "Gemini", 8, request, parse


def openai_compatible_request(prompt: str):
    """Any /v1/chat/completions server with json_schema output, e.g. LM Studio or Ollama."""
    base, model = os.getenv("AGENT_LLM_BASE_URL"), os.getenv("AGENT_LLM_MODEL")
    if not base or not model:
        raise HTTPException(503, "Feedback LLM is not configured.")
    timeout = float(os.getenv("AGENT_LLM_TIMEOUT_S", "8"))
    key = os.getenv("AGENT_LLM_API_KEY")
    item = {"type": "object", "required": ["category", "weight"], "additionalProperties": False,
            "properties": {"category": {"type": "string"}, "weight": {"type": "number"}}}
    schema = {"type": "object", "required": ["adjustments"], "additionalProperties": False,
              "properties": {"adjustments": {"type": "array", "items": item}}}
    request = dict(
        url=f"{base.rstrip('/')}/chat/completions", timeout=timeout,
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "temperature": 0, "messages": [{"role": "user", "content": prompt}],
              "response_format": {"type": "json_schema",
                                  "json_schema": {"name": "adjustments", "strict": True, "schema": schema}}},
    )

    def parse(data):
        return Adjustments.model_validate_json(data["choices"][0]["message"]["content"]).adjustments
    return model, timeout, request, parse


PROVIDERS = {"gemini": gemini_request, "openai_compatible": openai_compatible_request}


async def interpret(votes: list[dict]) -> dict[str, float]:
    provider = os.getenv("AGENT_LLM_PROVIDER", "gemini")
    if provider not in PROVIDERS:
        raise HTTPException(503, f"Unknown feedback provider {provider!r}.")
    name, timeout, request, parse = PROVIDERS[provider](PROMPT + json.dumps(votes))
    try:
        async with asyncio.timeout(timeout), httpx.AsyncClient() as client:
            response = await client.post(**request)
            response.raise_for_status()
            items = parse(response.json())
            weights = {item.category: item.weight for item in items}
            if len(weights) != len(items) or set(weights) != {vote["category"] for vote in votes}:
                raise ValueError("Unexpected categories")
            return weights
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(504, "Feedback timed out. Please retry.") from None
    except httpx.HTTPStatusError as error:
        raise provider_error(error, name) from None
    except httpx.HTTPError:
        raise HTTPException(503, f"{name} is unavailable. Please retry.") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, f"{name} returned invalid feedback. Please retry.") from None


async def refine(request: FeedbackRequest, service: RecommendationService) -> FeedbackResponse:
    pool, previous = await run_in_threadpool(service.prepare, request, allow_expired=True)
    by_id = {p.place["id"]: p.place for p in pool.candidates}
    current = request.current_place_ids
    votes = {v.place_id: v.vote for v in request.feedback}
    if (len(set(current)) != len(current) or len(votes) != len(request.feedback)
            or not (set(current) | set(votes)) <= by_id.keys()):
        raise HTTPException(422, "Duplicate or ineligible place ID.")
    # Fail before spending a provider call if accepted results cannot be signed.
    ensure_signing_configured()
    weights = {}
    if previous and votes == previous.votes:
        weights = previous.weights
    elif votes:
        weights = await interpret([
            {"place": by_id[i]["name"], "category": by_id[i]["category"] or "Other", "vote": vote}
            for i, vote in votes.items()
        ])

    positions = {i: n for n, i in enumerate(by_id)}
    if previous:
        positions.update({i: n for n, i in enumerate(rank_candidates(pool, previous))})
        positions.update(previous.liked_positions)
    accepted = AcceptedContext(
        version=2, source_version=pool.model_version, pool_digest=pool_digest(pool),
        session_id=request.session_id, tripworld_region_id=request.tripworld_region_id,
        visited_place_ids=sorted(set(request.visited_place_ids)), votes=votes, weights=weights,
        dest_month=request.dest_month, home_region_id=request.home_region_id,
        liked_positions={i: positions[i] for i, vote in votes.items() if vote == "like"},
        expires_at=int(time.time()) + TOKEN_TTL,
    )
    result = build_recommendations(pool, request, accepted)
    ids = [p.id for p in result.results]
    return FeedbackResponse(**result.model_dump(), accepted_context=sign_context(accepted),
                            added_place_ids=[i for i in ids if i not in current],
                            removed_place_ids=[i for i in current if i not in ids],
                            update_summary=f"{len(ids)} places in this view after generation.")
