from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://fovea:fovea@localhost:5433/fovea"
    jwt_secret: str = "dev-only-change-me-0123456789abcdef"
    jwt_minutes: int = 12 * 60
    # auto: anthropic if ANTHROPIC_API_KEY, else gemini if GEMINI_API_KEY, else deterministic.
    llm_provider: str = "auto"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    gemini_api_key: str = ""
    # gemini-2.5-flash was deprecated (earliest shutdown 1 Dec 2026) and now returns 404 for this project.
    # 3.5 Flash-Lite is Google's recommended model for new projects. Override with GEMINI_MODEL.
    gemini_model: str = "gemini-3.5-flash-lite"
    # Free-tier quota protection. Each Gemini API call counts (one chat message may need several).
    # Enforced in-process with a lock; run a single API process (the start scripts do).
    gemini_max_requests_per_minute: int = 8
    gemini_max_requests_per_day: int = 150
    llm_max_output_tokens: int = 1024
    llm_max_steps_per_message: int = 8  # model calls per chat message (a normal order needs 1-5)
    confirmation_ttl_seconds: int = 600
    # IANA timezone of the bakery's wall clock. Pickup times are spoken, shown and validated on it.
    bakery_timezone: str = "Asia/Kolkata"
    cors_origins: str = "http://localhost:5173,http://localhost:4173"


@lru_cache
def settings() -> Settings:
    return Settings()
