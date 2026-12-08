"""Session lifecycle and Redis/DB synchronization service."""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.crypto import generate_csrf_token, generate_session_id, hash_token, verify_csrf_token
from app.models import AuthSession
from app.schemas import SessionOut


class SessionService:
    """Manages session creation, lookup, sliding/absolute TTL, and revocation."""

    def __init__(self, redis: Redis) -> None:
        self.redis, self.session_ttl = redis, settings.session_ttl

    async def create_session(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        username: str,
        roles: list[str],
        permissions: list[str],
        ip_address: str | None = None,
        user_agent: str | None = None,
        device_fingerprint: str | None = None,
        must_change_password: bool = False,
    ) -> tuple[str, str, int]:
        sid, csrf = generate_session_id(), generate_csrf_token()
        now, now_dt = int(time.time()), datetime.now(UTC)
        data: dict[str | bytes, bytes | float | int | str] = {
            "user_id": str(user_id),
            "username": username,
            "roles": json.dumps(roles),
            "permissions": json.dumps(permissions),
            "csrf_token": csrf,
            "ip_address": ip_address or "",
            "user_agent": user_agent or "",
            "created_at": str(now),
            "last_seen_at": str(now),
            "must_change_password": str(bool(must_change_password)),
        }
        skey, ukey = f"session:{sid}", f"user_sessions:{user_id}"
        pipe = self.redis.pipeline()
        pipe.hset(skey, mapping=data).expire(skey, self.session_ttl)
        pipe.sadd(ukey, sid).expire(ukey, self.session_ttl * 7)
        await pipe.execute()

        db.add(
            AuthSession(
                id=sid,
                user_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                device_fingerprint=device_fingerprint,
                csrf_token_hash=hash_token(csrf),
                expires_at=now_dt + timedelta(seconds=self.session_ttl),
                last_active_at=now_dt,
            )
        )
        await db.commit()
        return sid, csrf, self.session_ttl

    async def get_session(self, session_id: str, extend_ttl: bool = True) -> dict[str, Any] | None:
        skey = f"session:{session_id}"
        raw = await self.redis.hgetall(skey)
        if not raw:
            return None

        created_at = int(raw.get("created_at", 0))
        if extend_ttl:
            now, pipe = int(time.time()), self.redis.pipeline()
            if created_at and now - created_at >= settings.absolute_session_ttl:
                pipe.delete(skey)
                if uid := raw.get("user_id"):
                    pipe.srem(f"user_sessions:{uid}", session_id)
                await pipe.execute()
                return None
            await pipe.hset(skey, "last_seen_at", str(now)).expire(skey, self.session_ttl).execute()

        return {
            **{
                k: raw.get(k)
                for k in ("user_id", "username", "csrf_token", "ip_address", "user_agent")
            },
            "session_id": session_id,
            "roles": json.loads(raw.get("roles", "[]")),
            "permissions": json.loads(raw.get("permissions", "[]")),
            "created_at": created_at,
            "last_seen_at": int(raw.get("last_seen_at", 0)),
            "must_change_password": raw.get("must_change_password", "False"),
        }

    async def introspect_session(
        self, session_id: str, csrf_token: str | None = None
    ) -> dict[str, Any]:
        data = await self.get_session(session_id, extend_ttl=True)
        if not data:
            return {"active": False}
        ttl = await self.redis.ttl(f"session:{session_id}")
        csrf_valid = (
            verify_csrf_token(data.get("csrf_token", ""), csrf_token)
            if csrf_token is not None
            else None
        )
        return {
            "active": True,
            **{k: data[k] for k in ("user_id", "username", "roles", "permissions")},
            "csrf_valid": csrf_valid,
            "expires_in": self.session_ttl if ttl < 0 else ttl,
        }

    async def _mark_revoked(self, db: AsyncSession, *conds: Any) -> None:
        await db.execute(
            update(AuthSession)
            .where(*conds)
            .values(is_revoked=True, last_active_at=datetime.now(UTC))
        )
        await db.commit()

    async def revoke_session(self, db: AsyncSession, session_id: str) -> bool:
        skey = f"session:{session_id}"
        uid = await self.redis.hget(skey, "user_id")
        pipe = self.redis.pipeline().delete(skey)
        if uid:
            pipe.srem(f"user_sessions:{uid}", session_id)
        await pipe.execute()
        await self._mark_revoked(db, AuthSession.id == session_id)
        return True

    async def revoke_all_user_sessions(
        self, db: AsyncSession, user_id: uuid.UUID, keep_session_id: str | None = None
    ) -> int:
        ukey = f"user_sessions:{user_id}"
        targets = [s for s in await self.redis.smembers(ukey) if s != keep_session_id]
        if not targets:
            return 0
        pipe = self.redis.pipeline()
        for sid in targets:
            pipe.delete(f"session:{sid}").srem(ukey, sid)
        await pipe.execute()
        conds = [AuthSession.user_id == user_id, AuthSession.is_revoked.is_(False)]
        if keep_session_id:
            conds.append(AuthSession.id != keep_session_id)
        await self._mark_revoked(db, *conds)
        return len(targets)

    async def set_field(self, session_id: str, field: str, value: str) -> None:
        await self.redis.hset(f"session:{session_id}", field, value)

    async def list_user_sessions(
        self, db: AsyncSession, user_id: uuid.UUID, current_session_id: str | None = None
    ) -> list[SessionOut]:
        stmt = (
            select(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.is_revoked.is_(False),
                AuthSession.expires_at > datetime.now(UTC),
            )
            .order_by(AuthSession.last_active_at.desc())
        )
        rows = (await db.execute(stmt)).scalars().all()
        return [
            SessionOut.model_validate(s).model_copy(
                update={"is_current": s.id == current_session_id}
            )
            for s in rows
        ]
