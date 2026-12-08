"""Pydantic request/response schemas for Auth Service."""

import uuid
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class _OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserLoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(_OrmModel):
    id: uuid.UUID
    username: str
    email: str
    display_name: str | None = None
    status: str
    is_superuser: bool
    must_change_password: bool = False
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    last_login_at: datetime | None = None
    created_at: datetime


class AdminUserOut(UserOut):
    status_reason: str | None = None


class UpdateProfileRequest(BaseModel):
    username: str | None = Field(
        default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$"
    )
    email: EmailStr | None = None
    display_name: str | None = Field(default=None, max_length=64)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class SessionOut(_OrmModel):
    id: str
    user_id: uuid.UUID
    ip_address: str | None = None
    user_agent: str | None = None
    is_current: bool = False
    expires_at: datetime
    last_active_at: datetime
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserOut
    expires_in: int


class CsrfResponse(BaseModel):
    csrf_token: str


class RoleOut(_OrmModel):
    id: str
    name: str
    description: str | None = None
    is_system: bool
    permissions: list[str] = Field(default_factory=list)


class AuditEventOut(_OrmModel):
    id: int
    event_id: uuid.UUID
    user_id: uuid.UUID | None
    event_type: str
    status: str
    ip_address: str | None
    user_agent: str | None
    trace_id: str | None
    payload: dict[str, Any] | None
    created_at: datetime


class PageParams(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class PagedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int

    @classmethod
    def build(cls, items: list[T], total: int, params: PageParams) -> "PagedResponse[T]":
        return cls(items=items, total=total, page=params.page, page_size=params.page_size)


class ProvisionUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    email: EmailStr
    display_name: str | None = Field(default=None, max_length=64)
    roles: list[str] = Field(..., min_length=1)


class ProvisionUserResponse(BaseModel):
    user: AdminUserOut
    initial_password: str
    expires_at: datetime


ResetPasswordResponse = ProvisionUserResponse


class SuspendRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class ReplaceRolesRequest(BaseModel):
    roles: list[str] = Field(..., min_length=1)


class SessionIntrospectRequest(BaseModel):
    session_id: str
    csrf_token: str | None = None


class SessionIntrospectResponse(BaseModel):
    active: bool
    user_id: uuid.UUID | None = None
    username: str | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    csrf_valid: bool | None = None
    expires_in: int | None = None


class PrincipalAssertionRequest(BaseModel):
    session_id: str
    ttl: int | None = 60
    custom_claims: dict[str, Any] | None = None


class PrincipalAssertionResponse(BaseModel):
    assertion_token: str
    token_type: str = "Bearer"
    expires_in: int
    kid: str
    algorithm: str
