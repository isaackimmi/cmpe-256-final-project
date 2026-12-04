"""Safe provider diagnostics: never return response bodies, prompts, or keys."""
import logging

import httpx
from fastapi import HTTPException

logger = logging.getLogger(__name__)


def provider_error(error: httpx.HTTPStatusError, model: str) -> HTTPException:
    status = error.response.status_code
    # Do not log the exception: its URL or response body may contain credentials.
    logger.warning("Planner provider rejected request: model=%s HTTP=%s", model, status)
    advice = {
        400: "The provider rejected the request. Check the model's structured-output support and API-key validity.",
        401: "The provider rejected its API key. Check the backend API key.",
        403: "The provider denied access. Check API-key restrictions, permissions, and service availability in your region.",
        404: "The configured model or endpoint was not found. Check the backend model name and provider URL.",
        429: "The provider's rate limit or quota was exceeded. Check the API project's quota and billing before retrying.",
    }.get(status, "The provider is temporarily unavailable. Please retry later.")
    # Google can report bad keys as HTTP 400. Return only recognized categories,
    # never its free-form message, which can contain request data or credentials.
    if status == 400:
        try:
            body = error.response.json()
            problem = body.get("error", {}) if isinstance(body, dict) else {}
            if isinstance(problem, dict):
                details = problem.get("details", [])
                invalid_key = isinstance(details, list) and any(
                    isinstance(item, dict) and item.get("reason") == "API_KEY_INVALID"
                    for item in details
                )
                message = problem.get("message", "")
                if isinstance(message, str):
                    invalid_key |= "api key not valid" in message.lower()
                if invalid_key:
                    advice = "Google reports API_KEY_INVALID. Replace the backend Gemini API key and restart the backend."
                elif isinstance(message, str) and "schema" in message.lower():
                    advice = "Google rejected the structured-output schema. Check the planner request's schema compatibility."
        except ValueError:
            pass
    return HTTPException(
        429 if status == 429 else 503,
        f"{model} request failed (provider HTTP {status}). {advice} Your previous plan is saved.",
    )
