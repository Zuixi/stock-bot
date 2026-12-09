"""Application configuration loaded from environment variables."""

import json
from pathlib import Path
from typing import cast

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    app_env: str = "development"
    app_debug: bool = False
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_version: str = "dev"
    app_commit: str = "none"
    app_branch: str = ""
    database_url: str = "postgresql+asyncpg://stock_user:stock_pass@localhost:5432/stock_bot"
    database_pool_size: int = 10
    database_max_overflow: int = 20
    ops_api_token: str = ""
    redis_url: str = "redis://localhost:6379/0"
    redis_default_ttl: int = 300
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    rabbitmq_exchange: str = "stock_bot.topic"
    tushare_token: str = ""
    t0_after_close_enabled: bool = True
    industry_data_source: str = "mock"
    caaa_sow_article_url: str = ""
    sw_data_dir: str = ""
    auth_enabled: bool = True
    auth_jwks_url: str = "http://auth-service:8001/.well-known/jwks.json"
    auth_issuer: str = "stock-bot-auth"
    auth_audience: str = "urn:stock-bot:api"
    auth_jwks_cache_ttl: int = 3600
    auth_leeway: int = 5
    auth_public_key_pem: str | None = None
    cors_origins: str = "http://localhost:12280,http://127.0.0.1:12280,http://localhost:5173"

    @field_validator("cors_origins", mode="after")
    @classmethod
    def parse_cors_origins(cls, v: str) -> list[str]:
        if not v:
            return []
        try:
            return cast(list[str], json.loads(v))
        except (json.JSONDecodeError, TypeError):
            return [o.strip() for o in v.split(",") if o.strip()]

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


settings = Settings()
