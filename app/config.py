"""Central, validated settings for ClarifySQL, loaded from environment / .env."""
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All app settings. Env var names match field names (case-insensitive)."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # LLM
    llm_provider: Literal["gemini", "openai", "ollama"] = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    ollama_model: str | None = None

    # Database and safety limits
    db_url: str = "sqlite:///data/shop.db"
    max_rows: int = 200          # cap on rows returned to the UI
    query_timeout_s: int = 10    # cap on query run time

    @field_validator(
        "gemini_api_key", "gemini_model", "openai_api_key",
        "openai_model", "ollama_model", mode="before",
    )
    @classmethod
    def empty_to_none(cls, v: object) -> object:
        """Treat blank values in .env (e.g. 'GEMINI_MODEL=') as 'not set'."""
        if isinstance(v, str) and not v.strip():
            return None
        return v

    def require_llm_config(self) -> None:
        """Raise ValueError if the chosen provider is missing its settings.

        Called when we first use the LLM (Step 4), not at startup, so
        Steps 1-3 work without any API key.
        """
        p = self.llm_provider
        if p == "gemini" and not (self.gemini_api_key and self.gemini_model):
            raise ValueError("Set GEMINI_API_KEY and GEMINI_MODEL in .env")
        if p == "openai" and not (self.openai_api_key and self.openai_model):
            raise ValueError("Set OPENAI_API_KEY and OPENAI_MODEL in .env")
        if p == "ollama" and not self.ollama_model:
            raise ValueError("Set OLLAMA_MODEL in .env")


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance (read once, then cached)."""
    return Settings()