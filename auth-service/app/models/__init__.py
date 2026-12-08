"""ORM models for Auth Service."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

_DT = sa.DateTime(timezone=True)


def _ufk(ondelete: str = "CASCADE") -> sa.ForeignKey:
    return sa.ForeignKey("auth_users.id", ondelete=ondelete)


UuidPK = Annotated[uuid.UUID, mapped_column(sa.Uuid(True), primary_key=True, default=uuid.uuid4)]
TzDT = Annotated[datetime, mapped_column(_DT)]
OptTzDT = Annotated[datetime | None, mapped_column(_DT)]
CreatedAt = Annotated[datetime, mapped_column(_DT, server_default=sa.func.now())]
UpdatedAt = Annotated[
    datetime, mapped_column(_DT, server_default=sa.func.now(), onupdate=sa.func.now())
]


def _owned(target: str, bp: str, **kw: Any) -> Any:
    return relationship(target, back_populates=bp, cascade="all, delete-orphan", **kw)


class AuthUser(Base):
    __tablename__ = "auth_users"
    __table_args__ = (
        sa.UniqueConstraint("username", name="uq_auth_users_username"),
        sa.UniqueConstraint("email", name="uq_auth_users_email"),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'locked', 'pending_verification')",
            name="chk_auth_user_status",
        ),
        sa.Index("idx_auth_users_status", "status"),
        sa.Index("idx_auth_users_created_at", "created_at"),
    )

    id: Mapped[UuidPK]
    username: Mapped[str] = mapped_column(sa.String(64))
    email: Mapped[str] = mapped_column(sa.String(255))
    display_name: Mapped[str | None] = mapped_column(sa.String(64))
    status: Mapped[str] = mapped_column(sa.String(32), default="active")
    status_reason: Mapped[str | None] = mapped_column(sa.String(255))
    is_superuser: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    failed_attempts: Mapped[int] = mapped_column(sa.Integer, default=0)
    locked_until: Mapped[OptTzDT]
    last_login_at: Mapped[OptTzDT]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    credentials: Mapped[list[AuthCredential]] = _owned("AuthCredential", "user")
    user_roles: Mapped[list[AuthUserRole]] = _owned(
        "AuthUserRole", "user", foreign_keys="[AuthUserRole.user_id]"
    )
    sessions: Mapped[list[AuthSession]] = _owned("AuthSession", "user")


class AuthCredential(Base):
    __tablename__ = "auth_credentials"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "auth_type", name="uq_auth_credentials_user_type"),
        sa.Index("idx_auth_credentials_user_id", "user_id"),
    )

    id: Mapped[UuidPK]
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True), _ufk())
    auth_type: Mapped[str] = mapped_column(sa.String(32), default="password")
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    salt: Mapped[str | None] = mapped_column(sa.String(64))
    must_change_password: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    temp_password_expires_at: Mapped[OptTzDT]
    password_updated_at: Mapped[CreatedAt]
    created_at: Mapped[CreatedAt]
    user: Mapped[AuthUser] = relationship("AuthUser", back_populates="credentials")


class AuthRole(Base):
    __tablename__ = "auth_roles"

    id: Mapped[str] = mapped_column(sa.String(32), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(64))
    description: Mapped[str | None] = mapped_column(sa.String(255))
    is_system: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
    role_permissions: Mapped[list[AuthRolePermission]] = _owned("AuthRolePermission", "role")
    user_roles: Mapped[list[AuthUserRole]] = _owned("AuthUserRole", "role")


class AuthPermission(Base):
    __tablename__ = "auth_permissions"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    module: Mapped[str] = mapped_column(sa.String(32))
    name: Mapped[str] = mapped_column(sa.String(64))
    description: Mapped[str | None] = mapped_column(sa.String(255))
    created_at: Mapped[CreatedAt]
    role_permissions: Mapped[list[AuthRolePermission]] = _owned("AuthRolePermission", "permission")


class AuthRolePermission(Base):
    __tablename__ = "auth_role_permissions"

    role_id: Mapped[str] = mapped_column(
        sa.String(32), sa.ForeignKey("auth_roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[str] = mapped_column(
        sa.String(64), sa.ForeignKey("auth_permissions.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[CreatedAt]
    role: Mapped[AuthRole] = relationship("AuthRole", back_populates="role_permissions")
    permission: Mapped[AuthPermission] = relationship(
        "AuthPermission", back_populates="role_permissions"
    )


class AuthUserRole(Base):
    __tablename__ = "auth_user_roles"
    __table_args__ = (sa.Index("idx_auth_user_roles_user", "user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True), _ufk(), primary_key=True)
    role_id: Mapped[str] = mapped_column(
        sa.String(32), sa.ForeignKey("auth_roles.id", ondelete="CASCADE"), primary_key=True
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(True), _ufk("SET NULL"))
    created_at: Mapped[CreatedAt]
    user: Mapped[AuthUser] = relationship(
        "AuthUser", back_populates="user_roles", foreign_keys=[user_id]
    )
    role: Mapped[AuthRole] = relationship("AuthRole", back_populates="user_roles")


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        sa.Index("idx_auth_sessions_user_id", "user_id", "is_revoked"),
        sa.Index("idx_auth_sessions_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True), _ufk())
    ip_address: Mapped[str | None] = mapped_column(sa.String(45))
    user_agent: Mapped[str | None] = mapped_column(sa.Text)
    device_fingerprint: Mapped[str | None] = mapped_column(sa.String(128))
    csrf_token_hash: Mapped[str] = mapped_column(sa.String(64))
    is_revoked: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    expires_at: Mapped[TzDT]
    last_active_at: Mapped[CreatedAt]
    created_at: Mapped[CreatedAt]
    user: Mapped[AuthUser] = relationship("AuthUser", back_populates="sessions")


class AuthRefreshTokenFamily(Base):
    __tablename__ = "auth_refresh_token_families"
    __table_args__ = (
        sa.UniqueConstraint("token_hash", name="uq_auth_token_hash"),
        sa.Index("idx_auth_rt_family", "family_id"),
        sa.Index("idx_auth_rt_user", "user_id"),
    )

    id: Mapped[UuidPK]
    family_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True))
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True), _ufk())
    token_hash: Mapped[str] = mapped_column(sa.String(64))
    sequence: Mapped[int] = mapped_column(sa.Integer, default=1)
    is_used: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    is_revoked: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    expires_at: Mapped[TzDT]
    created_at: Mapped[CreatedAt]


class AuthAuditEvent(Base):
    __tablename__ = "auth_audit_events"
    __table_args__ = (
        sa.Index("idx_auth_audit_user_id", "user_id", "created_at"),
        sa.Index("idx_auth_audit_event_type", "event_type", "created_at"),
        sa.Index("idx_auth_audit_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(True), default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid(True), _ufk("SET NULL"))
    event_type: Mapped[str] = mapped_column(sa.String(64))
    status: Mapped[str] = mapped_column(sa.String(32))
    ip_address: Mapped[str | None] = mapped_column(sa.String(45))
    user_agent: Mapped[str | None] = mapped_column(sa.String)
    trace_id: Mapped[str | None] = mapped_column(sa.String(64))
    payload: Mapped[dict[str, Any] | None] = mapped_column(
        sa.JSON().with_variant(JSONB, "postgresql")
    )
    created_at: Mapped[CreatedAt]
