"""Application configuration loaded via pydantic-settings from environment/.env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Centralized typed application settings."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application metadata
    app_name: str = "MediaGuard AI"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_version: str = "0.1.0"
    api_prefix: str = "/api"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    # Server & CORS
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    max_upload_size_mb: int = 500
    storage_root: Path = PROJECT_ROOT / "storage"

    # Security & Auth (Phase 3)
    jwt_secret_key: str = "CHANGE_ME_IN_LOCAL_ENV_ONLY"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7
    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    brevo_sender_name: str = "MediaGuard AI"
    otp_expire_minutes: int = 10
    otp_resend_cooldown_seconds: int = 60
    otp_max_attempts: int = 5
    otp_resends_per_hour: int = 5

    @field_validator("jwt_secret_key")
    @classmethod
    def reject_placeholder_secret_outside_development(cls, value: str, info: ValidationInfo) -> str:
        env = info.data.get("app_env", "development")
        normalized = value.strip().casefold()
        placeholders = {"", "changeme", "change_me_in_local_env_only"}
        if env != "development" and (normalized in placeholders or normalized.startswith("change_me_")):
            raise ValueError("JWT_SECRET_KEY must be explicitly configured outside development.")
        return value

    # Database & Queue (Phase 2)
    database_url: str = "postgresql+asyncpg://mediaguard:mediaguard@localhost:5432/mediaguard"
    sync_database_url: str = "postgresql+psycopg://mediaguard:mediaguard@localhost:5432/mediaguard"
    redis_url: str = "redis://localhost:6379/0"
    auto_init_db: bool = True

    # Provider Router
    degraded_mode: bool = False
    provider_config_path: Path = PROJECT_ROOT / "backend" / "config" / "providers.yaml"

    # External AI & Data APIs (all optional; read from environment/.env)
    gemini_api_key: str = ""
    groq_api_key: str = ""
    deepgram_api_key: str = ""
    assemblyai_api_key: str = ""
    openrouter_api_key: str = ""
    mistral_api_key: str = ""
    nvidia_api_key: str = ""
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    youtube_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Accept either a JSON list or comma-separated string from env vars."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return ["http://localhost:5173"]

    @property
    def max_upload_size_bytes(self) -> int:
        """Maximum upload payload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
