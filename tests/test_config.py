"""Tests for the config loader (isolated from the real .env file)."""
import pytest
from pydantic import ValidationError

from app.config import Settings


def make(**env: str) -> Settings:
    """Build Settings ignoring .env so tests don't depend on your machine."""
    return Settings(_env_file=None, **env)


def test_defaults() -> None:
    s = make()
    assert s.llm_provider == "gemini"
    assert s.max_rows == 200


def test_blank_values_become_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "")
    assert make().gemini_model is None


def test_invalid_provider_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "banana")
    with pytest.raises(ValidationError):
        make()


def test_key_is_masked_and_missing_config_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-123")
    s = make()
    assert "fake-key-123" not in repr(s)          # secret never printed
    with pytest.raises(ValueError):               # model still missing
        s.require_llm_config()