"""Runtime configuration. All secrets come from the environment; nothing secret has a usable default."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_MARKERS = ("change-me", "changeme", "insecure", "example")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RASD_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # Runtime role: subject to row-level security, no access to the evaluation schema.
    database_url: str = "postgresql+psycopg://rasd_app:rasd_app_dev@localhost:5432/rasd"
    # Owner role: migrations, seed and dataset generation only. Never used by the API process.
    migration_database_url: str = "postgresql+psycopg://rasd_owner:rasd_owner_dev@localhost:5432/rasd"
    # Evaluator role: reads the hidden evaluation schema. Only the worker uses it, only for benchmark scoring.
    eval_database_url: str | None = None

    secret_key: str = Field(default="dev-insecure-secret-key-change-me-0000000000", min_length=32)
    field_encryption_key: str = "dev-insecure-fernet-key-change-me"

    cookie_secure: bool = False
    session_ttl_minutes: int = 8 * 60
    session_idle_minutes: int = 30
    mfa_required_for_privileged: bool = False
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    password_min_length: int = 12

    redis_url: str | None = None
    rate_limit_per_minute: int = 600
    login_rate_limit_per_minute: int = 10

    storage_dir: str = "./storage"
    max_upload_mb: int = 10
    clamav_host: str | None = None
    clamav_port: int = 3310

    cors_origins: list[str] = ["http://localhost:5173"]
    trusted_hosts: list[str] = ["*"]
    # Only enable behind a reverse proxy that overwrites X-Real-IP; otherwise clients could spoof their address.
    trust_proxy_headers: bool = False

    external_llm_enabled: bool = False  # never transfers customer data externally unless explicitly approved

    default_sla_hours: int = 48
    worker_poll_seconds: float = 1.0
    base_currency: str = "OMR"

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.environment == "production":
            problems = []
            for name in ("secret_key", "field_encryption_key"):
                value = getattr(self, name).lower()
                if any(m in value for m in INSECURE_MARKERS):
                    problems.append(f"{name} uses a development placeholder")
            if not self.cookie_secure:
                problems.append("cookie_secure must be true in production")
            if not self.mfa_required_for_privileged:
                problems.append("mfa_required_for_privileged must be true in production")
            if "*" in self.trusted_hosts:
                problems.append("trusted_hosts must be explicit in production")
            if self.external_llm_enabled:
                problems.append("external LLM must stay disabled until institution approval is recorded")
            if problems:
                raise ValueError("Refusing to start in production: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
