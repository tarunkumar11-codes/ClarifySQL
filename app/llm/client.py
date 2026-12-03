"""Provider-agnostic LLM client with structured JSON output and retries.

Supports Gemini, OpenAI, and Ollama using HTTP requests so model names stay
in ``.env`` / ``Settings`` and API keys remain wrapped in ``SecretStr`` until
the outbound authorization header is constructed.
"""

from __future__ import annotations

import json
import os
import re
import threading
from abc import ABC, abstractmethod
from typing import Any, Protocol, TypeVar

import requests
from pydantic import BaseModel, ValidationError
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class LLMError(Exception):
    """Base exception for non-retryable LLM failures."""


class LLMAuthError(LLMError):
    """Raised on authentication/authorization failures (HTTP 401/403)."""


class TransientLLMError(LLMError):
    """Raised on transient network, rate-limit, 5xx, or invalid-JSON errors."""


class LLMClient(Protocol):
    """Minimal interface shared by live and fake LLM clients."""

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> str:
        """Generate plain text from a prompt."""

    def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> T:
        """Generate and validate a Pydantic-structured JSON response."""


def _strip_json_fences(raw_text: str) -> str:
    """Strip optional markdown ```json fences around model output."""
    cleaned = raw_text.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match:
        return match.group(1).strip()
    return cleaned


class BaseStructuredLLM(ABC):
    """Shared retry + Pydantic JSON validation logic for LLM implementations."""

    def __init__(self, *, max_attempts: int = 3, retry_wait_s: float = 0.5) -> None:
        self.max_attempts = max_attempts
        self.retry_wait_s = retry_wait_s

    @abstractmethod
    def _complete_raw(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        """Execute one provider call and return raw text output."""

    def _run_with_retry(self, fn: Any) -> Any:
        retrying = Retrying(
            retry=retry_if_exception_type(TransientLLMError),
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=self.retry_wait_s, min=0, max=8),
            reraise=True,
        )
        return retrying(fn)

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> str:
        """Generate plain text with tenacity retries on transient errors."""
        return self._run_with_retry(
            lambda: self._complete_raw(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=False,
            )
        )

    def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> T:
        """Generate JSON matching ``response_model`` and validate with Pydantic."""
        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        structured_system = (
            f"{system_prompt}\n\n"
            "Return ONLY a valid JSON object matching this JSON Schema. "
            "Do not include markdown or extra commentary.\n"
            f"JSON Schema:\n{schema_json}"
        ).strip()

        def _attempt() -> T:
            raw = self._complete_raw(
                prompt,
                system_prompt=structured_system,
                temperature=temperature,
                json_mode=True,
            )
            cleaned = _strip_json_fences(raw)
            try:
                return response_model.model_validate_json(cleaned)
            except ValidationError as exc:
                raise TransientLLMError(
                    f"Model output failed schema validation for {response_model.__name__}."
                ) from exc

        return self._run_with_retry(_attempt)


class ProviderLLMClient(BaseStructuredLLM):
    """HTTP-based LLM client supporting Gemini, OpenAI, and Ollama."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        timeout_s: float = 30.0,
        max_attempts: int = 3,
        retry_wait_s: float = 0.5,
        ollama_base_url: str | None = None,
    ) -> None:
        super().__init__(max_attempts=max_attempts, retry_wait_s=retry_wait_s)
        self.settings = settings or get_settings()
        self.timeout_s = timeout_s
        self.ollama_base_url = (
            ollama_base_url
            or os.getenv("OLLAMA_BASE_URL")
            or "http://localhost:11434"
        ).rstrip("/")

    def _post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        provider: str,
    ) -> dict[str, Any]:
        """Send an HTTP POST request and classify error status codes safely."""
        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=self.timeout_s,
            )
        except requests.RequestException as exc:
            raise TransientLLMError(
                f"{provider} network error: {type(exc).__name__}"
            ) from exc

        status = response.status_code
        if status in (401, 403):
            raise LLMAuthError(f"{provider} authentication failed (HTTP {status}).")
        if status == 429 or status >= 500:
            raise TransientLLMError(f"{provider} transient HTTP error ({status}).")
        if status >= 400:
            detail = self._safe_error_detail(response)
            suffix = f": {detail}" if detail else "."
            raise LLMError(f"{provider} request rejected (HTTP {status}){suffix}")

        try:
            data = response.json()
        except ValueError as exc:
            raise TransientLLMError(f"{provider} returned non-JSON response.") from exc
        if not isinstance(data, dict):
            raise TransientLLMError(f"{provider} returned unexpected JSON payload.")
        return data

    def _safe_error_detail(self, response: requests.Response) -> str:
        """Extract a short, secret-scrubbed error message from an error response."""
        try:
            payload = response.json()
        except ValueError:
            return ""
        if not isinstance(payload, dict):
            return ""
        err = payload.get("error")
        if isinstance(err, dict):
            raw_msg = err.get("message")
        elif isinstance(err, str):
            raw_msg = err
        else:
            raw_msg = payload.get("message")
        if not isinstance(raw_msg, str):
            return ""

        msg = " ".join(raw_msg.split())
        for secret in (self.settings.gemini_api_key, self.settings.openai_api_key):
            if secret is not None:
                val = secret.get_secret_value()
                if val:
                    msg = msg.replace(val, "[REDACTED]")
        return msg[:200]

    def _call_gemini(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        assert self.settings.gemini_api_key is not None
        assert self.settings.gemini_model is not None
        model = self.settings.gemini_model.strip().removeprefix("models/")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/"
            f"models/{model}:generateContent"
        )
        gen_cfg: dict[str, Any] = {"temperature": temperature}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.gemini_api_key.get_secret_value(),
        }
        data = self._post_json(url, payload, headers, "gemini")
        try:
            candidates = data["candidates"]
            parts = candidates[0]["content"]["parts"]
            return str(parts[0]["text"])
        except (KeyError, IndexError, TypeError) as exc:
            raise TransientLLMError("Unexpected Gemini response structure.") from exc

    def _call_openai(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        assert self.settings.openai_api_key is not None
        assert self.settings.openai_model is not None
        url = "https://api.openai.com/v1/chat/completions"
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.settings.openai_model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.settings.openai_api_key.get_secret_value()}",
        }
        data = self._post_json(url, payload, headers, "openai")
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise TransientLLMError("Unexpected OpenAI response structure.") from exc

    def _call_ollama(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        assert self.settings.ollama_model is not None
        url = f"{self.ollama_base_url}/api/chat"
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.settings.ollama_model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"

        headers = {"Content-Type": "application/json"}
        data = self._post_json(url, payload, headers, "ollama")
        try:
            return str(data["message"]["content"])
        except (KeyError, TypeError) as exc:
            raise TransientLLMError("Unexpected Ollama response structure.") from exc

    def _complete_raw(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        self.settings.require_llm_config()
        provider = self.settings.llm_provider
        if provider == "gemini":
            return self._call_gemini(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=json_mode,
            )
        if provider == "openai":
            return self._call_openai(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=json_mode,
            )
        if provider == "ollama":
            return self._call_ollama(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=json_mode,
            )
        raise LLMError(f"Unsupported LLM provider: {provider}")


def create_llm_client(settings: Settings | None = None) -> ProviderLLMClient:
    """Create a configured ``ProviderLLMClient`` using application settings."""
    return ProviderLLMClient(settings=settings)


class CountingLLMClient(BaseStructuredLLM):
    """Wrapper around any ``LLMClient`` that counts every generate attempt.

    When wrapping a ``BaseStructuredLLM`` (``ProviderLLMClient`` or
    ``FakeLLMClient``), each ``tenacity`` retry invokes ``_complete_raw`` and
    is counted as a separate attempt.
    """

    def __init__(self, inner: LLMClient) -> None:
        max_attempts = (
            inner.max_attempts if isinstance(inner, BaseStructuredLLM) else 1
        )
        retry_wait_s = (
            inner.retry_wait_s if isinstance(inner, BaseStructuredLLM) else 0.0
        )
        super().__init__(max_attempts=max_attempts, retry_wait_s=retry_wait_s)
        self._inner = inner
        self._lock = threading.Lock()
        self.call_count: int = 0

    def reset_count(self) -> None:
        """Reset ``call_count`` to zero."""
        with self._lock:
            self.call_count = 0

    def _complete_raw(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        with self._lock:
            self.call_count += 1
        if isinstance(self._inner, BaseStructuredLLM):
            return self._inner._complete_raw(
                prompt,
                system_prompt=system_prompt,
                temperature=temperature,
                json_mode=json_mode,
            )
        raise LLMError("CountingLLMClient._complete_raw requires BaseStructuredLLM.")

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> str:
        if isinstance(self._inner, BaseStructuredLLM):
            return super().generate_text(
                prompt, system_prompt=system_prompt, temperature=temperature
            )
        self.call_count += 1
        return self._inner.generate_text(
            prompt, system_prompt=system_prompt, temperature=temperature
        )

    def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        *,
        system_prompt: str = "",
        temperature: float = 0.0,
    ) -> T:
        if isinstance(self._inner, BaseStructuredLLM):
            return super().generate_structured(
                prompt,
                response_model,
                system_prompt=system_prompt,
                temperature=temperature,
            )
        self.call_count += 1
        return self._inner.generate_structured(
            prompt,
            response_model,
            system_prompt=system_prompt,
            temperature=temperature,
        )
