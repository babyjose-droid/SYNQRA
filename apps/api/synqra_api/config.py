from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings (12-factor). In AWS, secrets arrive via ECS task secrets from Secrets Manager."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "local"  # local | dev | staging | production
    database_url: str = "postgresql+asyncpg://synqra:synqra@localhost:5432/synqra"
    # On AWS the URL is assembled from parts injected by ECS (password from the RDS-managed secret).
    db_host: str | None = None
    db_port: int = 5432
    db_name: str = "synqra"
    db_user: str | None = None
    db_password: str | None = None
    db_ssl: str | None = None  # "require" on RDS
    jwt_secret: str = Field(default="change-me-in-dev-only-not-for-production-use", min_length=32)
    jwt_ttl_minutes: int = 60
    cors_origins: list[str] = ["http://localhost:3000"]

    model_registry_path: Path = API_ROOT / "config" / "models.yaml"
    free_plan_credits: int = 20_000
    provider_timeout_seconds: float = 30.0
    max_output_tokens: int = 1024
    # Comma-separated providers to route to, e.g. "anthropic" to test with Claude only (mock models hidden).
    # Empty = every enabled model whose provider has a key, plus the mock.
    model_providers: str = ""

    # Jobs: "inline" (run immediately, tests), "local" (in-process asyncio, dev), "sqs" (AWS worker)
    job_mode: str = "local"
    sqs_queue_url: str | None = None
    aws_region: str = "ap-south-1"

    # Storage: "local" (filesystem, dev) or "s3"
    storage_backend: str = "local"
    local_storage_dir: Path = API_ROOT / ".data" / "files"
    s3_bucket: str | None = None
    max_upload_bytes: int = 25 * 1024 * 1024

    # Malware scanning: ClamAV daemon if configured, else built-in signature checks
    clamd_host: str | None = None
    clamd_port: int = 3310

    # Rate limits (requests per minute). Redis if configured, else per-process memory.
    redis_url: str | None = None
    rate_limit_per_minute: int = 60

    # Search provider for research (mock if no key)
    tavily_api_key: str | None = None

    # Billing (Razorpay). Mock checkout if no keys.
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None

    public_app_url: str = "http://localhost:3000"
    public_api_url: str = "http://localhost:8000"

    # Email: "outbox" (stored only, dev) or "ses" (Amazon SES v2)
    email_backend: str = "outbox"
    email_from: str = "SYNQRA <no-reply@synqra.ai>"

    # Integrations (OAuth apps you register with Slack / Google). Tokens are encrypted with this key.
    integrations_encryption_key: str | None = None  # Fernet key; required to store tokens
    slack_client_id: str | None = None
    slack_client_secret: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    notion_client_id: str | None = None
    notion_client_secret: str | None = None
    connector_sync_max_items: int = 500  # per workspace

    # OCR for scanned PDFs: "none" or "textract" (requires STORAGE_BACKEND=s3)
    log_format: str = "text"  # json in AWS
    log_level: str = "INFO"
    ocr_backend: str = "none"

    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None

    @model_validator(mode="after")
    def _assemble_db_url(self) -> "Settings":
        if self.db_host and self.db_user and self.db_password:
            url = (
                f"postgresql+asyncpg://{quote(self.db_user, safe='')}:{quote(self.db_password, safe='')}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
            self.database_url = url + (f"?ssl={self.db_ssl}" if self.db_ssl else "")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.jwt_secret.startswith("change-me"):
        raise RuntimeError("JWT_SECRET must be set in production")
    return settings
