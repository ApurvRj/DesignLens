from __future__ import annotations

import os
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_allowed_origins() -> list[str]:
    origins = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ]
    vercel_url = os.getenv("VERCEL_URL", "").strip()
    if vercel_url:
        origins.append(f"https://{vercel_url}")
    vercel_prod = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
    if vercel_prod:
        origins.append(f"https://{vercel_prod}")
    return origins


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "text-embedding-004"
    max_repair_attempts: int = 3
    confidence_threshold: float = 0.72
    host: str = "127.0.0.1"
    port: int = 8000

    # Security & Rate Limiting
    devpilot_api_key: str = ""
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 120
    rate_limit_llm_per_minute: int = 20
    max_request_bytes: int = 262144  # 256 KB
    allowed_origins: list[str] = _default_allowed_origins()


settings = Settings()
