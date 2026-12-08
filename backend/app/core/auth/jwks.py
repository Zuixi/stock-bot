"""Asynchronous JWKS key loader and local public key cache."""

import asyncio
import logging
import time
from typing import Any

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from app.config import settings

logger = logging.getLogger(__name__)


class JwksError(Exception):
    pass


class JwksFetchError(JwksError):
    pass


class KeyNotFoundError(JwksError):
    pass


class JwksClient:
    """Asynchronous JWKS key manager with local caching and single-flight refresh."""

    def __init__(
        self,
        jwks_url: str | None = None,
        cache_ttl: int | None = None,
        static_public_key_pem: str | None = None,
    ) -> None:
        self._jwks_url, self._cache_ttl = jwks_url, cache_ttl
        self._static_public_key_pem = static_public_key_pem
        self._keys: dict[str, Any] = {}
        self._last_fetched_at, self._lock, self._min_refresh_interval = 0.0, asyncio.Lock(), 2.0

    @property
    def jwks_url(self) -> str:
        return settings.auth_jwks_url if self._jwks_url is None else self._jwks_url

    @property
    def cache_ttl(self) -> int:
        return settings.auth_jwks_cache_ttl if self._cache_ttl is None else self._cache_ttl

    @property
    def static_public_key_pem(self) -> str | None:
        return (
            settings.auth_public_key_pem
            if self._static_public_key_pem is None
            else self._static_public_key_pem
        )

    def set_static_key(self, kid: str, public_key: Any) -> None:
        self._keys[kid] = public_key

    def clear_cache(self) -> None:
        self._keys.clear()
        self._last_fetched_at = 0.0

    async def fetch_keys(self, force: bool = False) -> dict[str, Any]:
        if not force and self._keys and (time.time() - self._last_fetched_at < self.cache_ttl):
            return self._keys
        async with self._lock:
            lim = self._min_refresh_interval if force else self.cache_ttl
            if self._keys and time.time() - self._last_fetched_at < lim:
                return self._keys
            if not (url := self.jwks_url):
                if self.static_public_key_pem:
                    return self._keys
                raise JwksFetchError("AUTH_JWKS_URL is not configured")
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    keys = resp.json().get("keys", [])
                new_keys: dict[str, Any] = {}
                for kd in keys:
                    if kid := kd.get("kid"):
                        try:
                            new_keys[kid] = RSAAlgorithm.from_jwk(kd)
                        except Exception as e:
                            logger.warning("Failed to parse JWK kid=%s: %s", kid, e)
                if new_keys:
                    self._keys, self._last_fetched_at = new_keys, time.time()
                return self._keys
            except Exception as e:
                logger.error("Failed to fetch JWKS from %s: %s", url, e)
                if self._keys:
                    return self._keys
                raise JwksFetchError(f"Failed to fetch JWKS from {url}: {e}") from e

    async def get_key_for_token(self, token: str) -> Any:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except Exception as exc:
            raise JwksError(f"Invalid JWT header format: {exc}") from exc
        if self.static_public_key_pem:
            return self.static_public_key_pem
        if kid and kid in self._keys:
            return self._keys[kid]
        await self.fetch_keys(force=True)
        if kid and kid in self._keys:
            return self._keys[kid]
        if not kid and len(self._keys) == 1:
            return next(iter(self._keys.values()))
        raise KeyNotFoundError(f"Public key for kid='{kid}' not found in JWKS")


jwks_client = JwksClient()
