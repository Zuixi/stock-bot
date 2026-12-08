"""Cryptographic utilities: Argon2id password hashing and opaque token generators."""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher, Type

from app.config import settings

argon2_hasher = PasswordHasher(
    time_cost=settings.argon2_time_cost,
    memory_cost=settings.argon2_memory_cost,
    parallelism=settings.argon2_parallelism,
    hash_len=settings.argon2_hash_len,
    salt_len=settings.argon2_salt_len,
    type=Type.ID,
)


def hash_password(plain_password: str) -> str:
    return str(argon2_hasher.hash(plain_password))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bool(argon2_hasher.verify(hashed_password, plain_password))
    except Exception:
        return False


def verify_and_update_password(
    plain_password: str, hashed_password: str
) -> tuple[bool, str | None]:
    if not verify_password(plain_password, hashed_password):
        return False, None
    rehash = (
        hash_password(plain_password) if argon2_hasher.check_needs_rehash(hashed_password) else None
    )
    return True, rehash


def generate_session_id() -> str:
    return f"sess_{secrets.token_hex(24)}"


def generate_csrf_token() -> str:
    return f"c_{secrets.token_hex(24)}"


def generate_family_id() -> str:
    return f"fam_{secrets.token_hex(16)}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_csrf_token(stored: str, supplied: str) -> bool:
    return bool(stored and supplied and hmac.compare_digest(stored, supplied))
