"""Tests for the provider-agnostic LLM wrapper and FakeLLMClient."""

from __future__ import annotations

from typing import Any

import pytest
import requests
from pydantic import BaseModel

from app.config import Settings
from app.llm import (
    FakeLLMClient,
    LLMAuthError,
    LLMError,
    ProviderLLMClient,
    TransientLLMError,
)


class SampleSQLPlan(BaseModel):
    sql: str
    is_ambiguous: bool


class DummyResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _settings(**overrides: str) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_fake_llm_structured_and_fence_stripping() -> None:
    fake = FakeLLMClient(
        responses=[
            '```json\n{"sql": "SELECT 1", "is_ambiguous": false}\n```',
        ]
    )
    result = fake.generate_structured("Count orders", SampleSQLPlan)
    assert result == SampleSQLPlan(sql="SELECT 1", is_ambiguous=False)
    assert len(fake.calls) == 1
    assert fake.calls[0].json_mode is True


def test_fake_llm_retries_transient_and_invalid_json() -> None:
    fake = FakeLLMClient(
        responses=[
            TransientLLMError("temporary 503"),
            "not valid json at all",
            {"sql": "SELECT COUNT(*) FROM orders", "is_ambiguous": True},
        ],
        max_attempts=3,
        retry_wait_s=0.0,
    )
    result = fake.generate_structured("How many orders?", SampleSQLPlan)
    assert result.sql == "SELECT COUNT(*) FROM orders"
    assert result.is_ambiguous is True
    assert len(fake.calls) == 3


def test_fake_llm_stops_on_auth_error_and_exhausts_retries() -> None:
    auth_fake = FakeLLMClient(
        responses=[LLMAuthError("bad key"), {"sql": "SELECT 1", "is_ambiguous": False}],
        max_attempts=3,
    )
    with pytest.raises(LLMAuthError):
        auth_fake.generate_structured("q", SampleSQLPlan)
    assert len(auth_fake.calls) == 1

    exhaust_fake = FakeLLMClient(
        responses=[
            TransientLLMError("err1"),
            TransientLLMError("err2"),
        ],
        max_attempts=2,
    )
    with pytest.raises(TransientLLMError):
        exhaust_fake.generate_text("hello")
    assert len(exhaust_fake.calls) == 2


def test_provider_gemini_uses_header_key_and_env_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_post(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        captured["timeout"] = timeout
        return DummyResponse(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": '{"sql": "SELECT 1", "is_ambiguous": false}'}
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)
    cfg = _settings(
        llm_provider="gemini",
        gemini_api_key="super-secret-gemini-key",
        gemini_model="test-gemini-model",
    )
    client = ProviderLLMClient(cfg, retry_wait_s=0.0)
    res = client.generate_structured("test prompt", SampleSQLPlan, temperature=0.2)

    assert res.sql == "SELECT 1"
    assert "test-gemini-model:generateContent" in captured["url"]
    assert "super-secret-gemini-key" not in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "super-secret-gemini-key"
    assert captured["json"]["generationConfig"]["responseMimeType"] == "application/json"
    assert captured["json"]["generationConfig"]["temperature"] == 0.2


def test_provider_openai_and_ollama_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        calls.append({"url": url, "json": json, "headers": headers})
        if "openai.com" in url:
            return DummyResponse(
                200,
                {"choices": [{"message": {"content": '{"sql": "SELECT 2", "is_ambiguous": true}'}}]},
            )
        return DummyResponse(
            200,
            {"message": {"content": '{"sql": "SELECT 3", "is_ambiguous": false}'}},
        )

    monkeypatch.setattr(requests, "post", fake_post)

    openai_client = ProviderLLMClient(
        _settings(
            llm_provider="openai",
            openai_api_key="sk-test-secret",
            openai_model="test-openai-model",
        ),
        retry_wait_s=0.0,
    )
    res_oai = openai_client.generate_structured("q", SampleSQLPlan)
    assert res_oai.sql == "SELECT 2"
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test-secret"
    assert calls[0]["json"]["model"] == "test-openai-model"
    assert calls[0]["json"]["response_format"] == {"type": "json_object"}

    ollama_client = ProviderLLMClient(
        _settings(llm_provider="ollama", ollama_model="test-local-model"),
        retry_wait_s=0.0,
    )
    res_oll = ollama_client.generate_structured("q", SampleSQLPlan)
    assert res_oll.sql == "SELECT 3"
    assert calls[1]["url"].endswith("/api/chat")
    assert calls[1]["json"]["model"] == "test-local-model"
    assert calls[1]["json"]["format"] == "json"


def test_provider_retries_429_and_never_leaks_key_on_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = {"n": 0}

    def fake_post_429(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return DummyResponse(429, {"error": "rate limit"})
        return DummyResponse(
            200,
            {"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(requests, "post", fake_post_429)
    client = ProviderLLMClient(
        _settings(
            llm_provider="openai",
            openai_api_key="sk-secret-999",
            openai_model="test-model",
        ),
        retry_wait_s=0.0,
    )
    assert client.generate_text("hi") == "ok"
    assert attempts["n"] == 2

    def fake_post_401(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        return DummyResponse(401, {"error": "invalid"})

    monkeypatch.setattr(requests, "post", fake_post_401)
    with pytest.raises(LLMAuthError) as exc_info:
        client.generate_text("hi")
    assert "sk-secret-999" not in str(exc_info.value)


def test_provider_missing_config_raises_value_error() -> None:
    client = ProviderLLMClient(_settings(llm_provider="gemini"), retry_wait_s=0.0)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        client.generate_text("hello")


def test_provider_gemini_strips_models_prefix_and_surfaces_safe_404_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_urls: list[str] = []

    def fake_post_ok(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        captured_urls.append(url)
        return DummyResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]},
        )

    monkeypatch.setattr(requests, "post", fake_post_ok)
    cfg = _settings(
        llm_provider="gemini",
        gemini_api_key="secret-gem-key",
        gemini_model="models/test-gemini-model",
    )
    client = ProviderLLMClient(cfg, retry_wait_s=0.0)
    assert client.generate_text("ping") == "OK"
    assert captured_urls[0].endswith("/v1beta/models/test-gemini-model:generateContent")

    def fake_post_404(url: str, json: Any, headers: dict[str, str], timeout: float) -> DummyResponse:
        return DummyResponse(
            404,
            {"error": {"message": "models/bad is not found; key=secret-gem-key"}},
        )

    monkeypatch.setattr(requests, "post", fake_post_404)
    with pytest.raises(LLMError) as exc_info:
        client.generate_text("ping")
    msg = str(exc_info.value)
    assert "HTTP 404" in msg
    assert "models/bad is not found" in msg
    assert "secret-gem-key" not in msg
    assert "[REDACTED]" in msg
