"""RSA key management, JWKS generation, and Principal Assertion signing."""

import base64
import secrets
import time
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import settings


def _b64url(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class KeyManager:
    def __init__(self) -> None:
        self.kid, self.algorithm = settings.jwt_kid, settings.jwt_algorithm
        if settings.jwt_private_key_pem:
            key = ser.load_pem_private_key(settings.jwt_private_key_pem.encode(), password=None)
            if not isinstance(key, rsa.RSAPrivateKey):
                raise ValueError("Configured private key is not an RSA private key")
            self.private_key = key
        else:
            self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public_key: rsa.RSAPublicKey = self.private_key.public_key()

    def get_private_key_pem(self) -> str:
        return self.private_key.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
        ).decode()

    def get_public_key_pem(self) -> str:
        return self.public_key.public_bytes(
            ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
        ).decode()

    def get_jwks(self) -> dict[str, list[dict[str, str]]]:
        n = self.public_key.public_numbers()
        meta = {"kty": "RSA", "use": "sig", "alg": self.algorithm, "kid": self.kid}
        return {"keys": [{**meta, "n": _b64url(n.n), "e": _b64url(n.e)}]}

    def sign_assertion(
        self,
        user_id: str,
        username: str,
        roles: list[str],
        permissions: list[str],
        session_id: str,
        ttl: int | None = None,
        custom_claims: dict[str, Any] | None = None,
    ) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": settings.jwt_issuer,
            "sub": user_id,
            "aud": settings.jwt_audience,
            "session_id": session_id,
            "username": username,
            "roles": roles,
            "permissions": permissions,
            "iat": now,
            "exp": now + (ttl if ttl is not None else settings.assertion_ttl),
            "jti": f"ast_{secrets.token_hex(16)}",
            **(custom_claims or {}),
        }
        return jwt.encode(
            payload,
            self.private_key,
            algorithm=self.algorithm,
            headers={"kid": self.kid, "typ": "JWT"},
        )

    def verify_assertion(self, token: str, leeway: int = 5) -> dict[str, Any]:
        return jwt.decode(
            token,
            self.public_key,
            algorithms=[self.algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            leeway=leeway,
        )


key_manager = KeyManager()
