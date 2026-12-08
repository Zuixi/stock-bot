"""Configuration settings for Auth Service."""

from functools import lru_cache
from typing import Literal

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "stock-bot-auth-service"
    app_env: str = "development"
    debug: bool = False
    database_url: str = "postgresql+asyncpg://stockbot:stockbot123@localhost:5432/stock_bot_auth"
    redis_url: str = "redis://localhost:6379/0"
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 4
    argon2_hash_len: int = 32
    argon2_salt_len: int = 16
    session_ttl: int = 86400
    absolute_session_ttl: int = 604800
    session_cookie_name: str = "stockbot_session"
    csrf_cookie_name: str = "stockbot_csrf"
    cookie_secure: bool = False
    cookie_httponly: bool = True
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    trust_forwarded_for: bool = False
    internal_api_token: str = ""
    temp_password_ttl_hours: int = 72
    jwt_issuer: str = "stock-bot-auth"
    jwt_audience: str = "urn:stock-bot:api"
    jwt_kid: str = "auth-key-2026-01"
    jwt_algorithm: str = "RS256"
    assertion_ttl: int = 60
    jwt_private_key_pem: str | None = None
    jwt_public_key_pem: str | None = None
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:80",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ]

    @field_validator("cookie_secure")
    @classmethod
    def require_secure_cookies_in_production(cls, v: bool, info: ValidationInfo) -> bool:
        if info.data.get("app_env", "development") == "production" and not v:
            raise ValueError("COOKIE_SECURE must be true when APP_ENV=production (HTTPS required)")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
