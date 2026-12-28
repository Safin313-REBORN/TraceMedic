from __future__ import annotations

import os
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Enforce strict msgpack serialization at module import for LangGraph checkpoints.
os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = "postgresql://tracemedic:tracemedic@localhost:5432/tracemedic"
    google_api_key: str | None = None
    gemini_api_key: str | None = None
    github_token: str | None = None

    tracemedic_fast_model: str = "google:gemini-4-hydrogen"
    tracemedic_reasoning_model: str = "google:gemini-4-hydrogen"
    tracemedic_fallback_model: str = "google:gemini-3.8-flash"

    langgraph_strict_msgpack: bool = True
    allowed_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,https://tracemedic.vercel.app"
    )

    max_patch_retries: int = 3
    max_run_tokens: int = 25000
    max_diff_lines: int = 40
    http_timeout_seconds: float = 15.0
    run_rate_limit_max: int = 10
    run_rate_limit_window_seconds: int = 300
    max_concurrent_runs: int = 4
    max_run_seconds: int = 120
    max_request_bytes: int = 32768
    mcp_rate_limit_max: int = 30

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if isinstance(value, str) and value.startswith("postgres://"):
            return "postgresql://" + value[len("postgres://") :]
        return value

    @property
    def resolved_google_api_key(self) -> str | None:
        key = (self.google_api_key or self.gemini_api_key or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
        return key or None

    def export_runtime_env(self) -> None:
        if self.langgraph_strict_msgpack:
            os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
        key = self.resolved_google_api_key
        if key:
            os.environ.setdefault("GOOGLE_API_KEY", key)
            os.environ.setdefault("GEMINI_API_KEY", key)

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip() and o.strip() != "*"]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.export_runtime_env()
    return settings
