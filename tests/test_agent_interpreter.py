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


LOCAL = {"AGENT_LLM_PROVIDER": "openai_compatible", "AGENT_LLM_BASE_URL": "http://127.0.0.1:1234/v1/",
         "AGENT_LLM_MODEL": "local-test-model", "AGENT_LLM_TIMEOUT_S": "12"}


def chat_response(content):
    return httpx.Response(200, request=httpx.Request("POST", "http://127.0.0.1:1234/v1/chat/completions"),
                          json={"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.fixture
def local_llm(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    for name, value in LOCAL.items():
        monkeypatch.setenv(name, value)


def test_openai_compatible_provider_returns_validated_weights(local_llm):
    provider = AsyncMock(return_value=chat_response('{"adjustments":[{"category":"Museum","weight":0.5}]}'))
    with patch("backend.services.agent.httpx.AsyncClient.post", new=provider):
        assert asyncio.run(interpret(VOTES)) == {"Museum": 0.5}
    request = provider.await_args.kwargs
    assert request["url"] == "http://127.0.0.1:1234/v1/chat/completions"
    assert request["timeout"] == 12 and "Authorization" not in request["headers"]
    assert request["json"]["model"] == "local-test-model"
    assert request["json"]["response_format"]["type"] == "json_schema"
    assert '"category": "Museum"' in request["json"]["messages"][0]["content"]


@pytest.mark.parametrize("content", [
    None, 'not JSON', '[{"category":"Museum","weight":1}]',
    '{"adjustments":[{"category":"Museum","weight":2}]}',
    '{"adjustments":[{"category":"Museum","weight":NaN}]}',
    '{"adjustments":[{"category":"Other","weight":1}]}', '{"adjustments":[]}',
    '{"adjustments":[{"category":"Museum","weight":1},{"category":"Museum","weight":0}]}',
])
def test_openai_compatible_invalid_adjustments_are_rejected(content, local_llm):
    with patch("backend.services.agent.httpx.AsyncClient.post", new=AsyncMock(return_value=chat_response(content))):
        with pytest.raises(HTTPException) as error:
            asyncio.run(interpret(VOTES))
    assert error.value.status_code == 502
    assert "local-test-model" in error.value.detail


@pytest.mark.parametrize("failure,status", [(httpx.ReadTimeout("Timeout"), 504), (httpx.ConnectError("Offline"), 503)])
def test_openai_compatible_network_failures_name_the_model(failure, status, local_llm):
    with patch("backend.services.agent.httpx.AsyncClient.post", new=AsyncMock(side_effect=failure)):
        with pytest.raises(HTTPException) as error:
            asyncio.run(interpret(VOTES))
    assert error.value.status_code == status
    assert "Gemini" not in error.value.detail


@pytest.mark.parametrize("unset", ["AGENT_LLM_BASE_URL", "AGENT_LLM_MODEL"])
def test_openai_compatible_requires_configuration(unset, local_llm, monkeypatch):
    monkeypatch.delenv(unset)
    provider = AsyncMock()
    with patch("backend.services.agent.httpx.AsyncClient.post", new=provider):
        with pytest.raises(HTTPException) as error:
            asyncio.run(interpret(VOTES))
    assert error.value.status_code == 503
    provider.assert_not_awaited()


def test_gemini_remains_the_default_provider(monkeypatch):
    monkeypatch.delenv("AGENT_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    response = httpx.Response(200, request=httpx.Request("POST", "https://provider.example"), json={
        "candidates": [{"content": {"parts": [{"text": '[{"category":"Museum","weight":-0.25}]'}]}}]})
    provider = AsyncMock(return_value=response)
    with patch("backend.services.agent.httpx.AsyncClient.post", new=provider):
        assert asyncio.run(interpret(VOTES)) == {"Museum": -0.25}
    assert "generativelanguage.googleapis.com" in provider.await_args.kwargs["url"]
    assert "timeout" not in provider.await_args.kwargs
