"""Provider failures must not become accepted model adjustments."""
import asyncio
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
import httpx
import pytest

from backend.services.agent import interpret

VOTES = [{"place": "Example museum", "category": "Museum", "vote": "like"}]


@pytest.mark.parametrize("text", [
    'not JSON', '[{"category":"Museum","weight":2}]',
    '[{"category":"Museum","weight":NaN}]',
    '[{"category":"Other","weight":1}]', '[]',
    '[{"category":"Museum","weight":1},{"category":"Museum","weight":0}]',
])
def test_invalid_provider_adjustments_are_rejected(text, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    response = httpx.Response(200, request=httpx.Request("POST", "https://provider.example"),
                              json={"candidates": [{"content": {"parts": [{"text": text}]}}]})
    with patch("backend.services.agent.httpx.AsyncClient.post", new=AsyncMock(return_value=response)):
        with pytest.raises(HTTPException) as error:
            asyncio.run(interpret(VOTES))
    assert error.value.status_code == 502


@pytest.mark.parametrize("failure,status", [(httpx.ReadTimeout("Timeout"), 504), (httpx.ConnectError("Offline"), 503)])
def test_provider_network_failures_remain_retryable(failure, status, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    provider = AsyncMock(side_effect=failure)
    with patch("backend.services.agent.httpx.AsyncClient.post", new=provider):
        with pytest.raises(HTTPException) as error:
            asyncio.run(interpret(VOTES))
    assert error.value.status_code == status
    assert provider.await_count == 1
