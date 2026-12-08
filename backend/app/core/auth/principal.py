"""Authenticated user principal and permission models."""

from typing import Any

from pydantic import BaseModel, Field


class Principal(BaseModel):
    user_id: str | None = None
    username: str | None = None
    email: str | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    trace_id: str | None = None
    session_id: str | None = None
    is_authenticated: bool = False

    def _chk(
        self, req: tuple[str, ...], own: list[str], mode: Any, allow_star: bool = False
    ) -> bool:
        if not self.is_authenticated:
            return False
        if "admin" in self.roles or (allow_star and "*:*" in self.permissions):
            return True
        return bool(mode(x in own for x in req))

    def has_role(self, *required_roles: str) -> bool:
        return self._chk(required_roles, self.roles, any)

    def has_all_roles(self, *required_roles: str) -> bool:
        return self._chk(required_roles, self.roles, all)

    def has_permission(self, *required_permissions: str) -> bool:
        return self._chk(required_permissions, self.permissions, any, True)

    def has_all_permissions(self, *required_permissions: str) -> bool:
        return self._chk(required_permissions, self.permissions, all, True)

    @classmethod
    def anonymous(cls, trace_id: str | None = None) -> "Principal":
        return cls(trace_id=trace_id, is_authenticated=False)
