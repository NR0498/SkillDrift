from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: str = "development"
    log_level: str = "INFO"
    log_format: str = "auto"

    sentry_dsn: SecretStr | None = None
    sentry_traces_sample_rate: float = 0.1

    database_url: str | None = None
    jobs_db_path: Path = Path("data/jobs.db")
    trends_db_path: Path = Path("data/trends.db")

    # Pre-connected pluggable job providers (all active by default)
    enabled_providers: str = "remoteok,remotive,arbeitnow,himalayas,jobicy"
    remoteok_url: str = "https://remoteok.com/api"
    remotive_url: str = "https://remotive.com/api/remote-jobs?category=software-dev"
    arbeitnow_url: str = "https://www.arbeitnow.com/api/job-board-api"
    himalayas_url: str = "https://himalayas.app/jobs/api?limit=100"
    jobicy_url: str = "https://jobicy.com/api/v2/remote-jobs?count=50"
    remoteok_user_agent: str = "SkillDrift/1.0"

    # Analytics & retention
    trend_window_days: int = 30
    solr_retention_days: int = 30
    retention_days: int = 180

    # Search (Apache Solr)
    solr_url: str = "http://localhost:8983/solr/jobs_core"
    solr_username: str | None = None
    solr_password: SecretStr | None = None
    solr_timeout_seconds: float = 10.0
    solr_circuit_cooldown_seconds: float = 30.0

    # Web security & rate limits
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000"
    rate_limit_enabled: bool = True
    rate_limit_search_per_minute: int = 60
    rate_limit_default_per_minute: int = 120

    # S3 / LocalStack
    s3_bucket: str | None = "skilldrift-output"
    aws_endpoint_url: str | None = "http://localhost:4566"
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = "test"
    aws_secret_access_key: SecretStr | None = SecretStr("test")
    aws_session_token: SecretStr | None = None

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def use_json_logs(self) -> bool:
        fmt = self.log_format.strip().lower()
        if fmt == "json":
            return True
        if fmt == "text":
            return False
        return self.is_production

    @property
    def is_vercel(self) -> bool:
        return bool(os.getenv("VERCEL"))

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def provider_list(self) -> list[str]:
        return [
            item.strip().lower()
            for item in self.enabled_providers.split(",")
            if item.strip()
        ]

    @property
    def normalized_database_url(self) -> str | None:
        if not self.database_url or not self.database_url.strip():
            return None
        url = self.database_url.strip()
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        return url

    @property
    def effective_aws_endpoint_url(self) -> str | None:
        if not self.aws_endpoint_url:
            return None
        if self.is_production and "localhost" in self.aws_endpoint_url:
            return None
        return self.aws_endpoint_url

    @property
    def effective_aws_access_key_id(self) -> str | None:
        if not self.aws_access_key_id:
            return None
        if self.is_production and self.aws_access_key_id == "test":
            return None
        return self.aws_access_key_id

    @property
    def effective_aws_secret_access_key(self) -> str | None:
        if not self.aws_secret_access_key:
            return None
        secret = self.aws_secret_access_key.get_secret_value()
        if not secret or (self.is_production and secret == "test"):
            return None
        return secret

    def ensure_local_directories(self) -> None:
        if not self.normalized_database_url and not self.is_vercel:
            self.jobs_db_path.parent.mkdir(parents=True, exist_ok=True)
            self.trends_db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_local_directories()
    return settings
