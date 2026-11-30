from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings (12-factor). In AWS, secrets arrive via ECS task secrets from Secrets Manager."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "local"  # local | dev | staging | production
    database_url: str = "postgresql+asyncpg://synqra:synqra@localhost:5432/synqra"
    jwt_secret: str = Field(default="change-me-in-dev-only-not-for-production-use", min_length=32)
    jwt_ttl_minutes: int = 60
    cors_origins: list[str] = ["http://localhost:3000"]

    model_registry_path: Path = API_ROOT / "config" / "models.yaml"
    free_plan_credits: int = 20_000
    provider_timeout_seconds: float = 30.0
    max_output_tokens: int = 1024

    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.jwt_secret.startswith("change-me"):
        raise RuntimeError("JWT_SECRET must be set in production")
    return settings
