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
    gemini_model: str = "gemini-2.5-flash"
    confirmation_ttl_seconds: int = 600
    cors_origins: str = "http://localhost:5173,http://localhost:4173"


@lru_cache
def settings() -> Settings:
    return Settings()
