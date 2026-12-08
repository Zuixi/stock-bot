"""Bootstrap CLI for the first admin account (ADR 0010, idempotent)."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import select

from app.core.database import async_session_factory as make_session_factory
from app.models import AuthCredential, AuthUser, AuthUserRole
from app.services.auth_service import provision_user

DEFAULT_ADMIN_USERNAME = "freedom"
DEFAULT_ADMIN_EMAIL = "zeebest@freedom.com"


async def _run_bootstrap(username: str, email: str, password: str) -> int:
    async with make_session_factory() as db:
        existing = (
            await db.execute(select(AuthUser).where(AuthUser.username == username))
        ).scalar_one_or_none()
        if existing is not None:
            role_q = select(AuthUserRole).where(
                AuthUserRole.user_id == existing.id, AuthUserRole.role_id == "admin"
            )
            if (await db.execute(role_q)).scalar_one_or_none() is None:
                db.add(AuthUserRole(user_id=existing.id, role_id="admin", assigned_by=None))
                await db.commit()
                print(f"[bootstrap] 用户 {username} 已存在，已补挂 admin 角色（密码未改动）")
            else:
                print(f"[bootstrap] 用户 {username} 已拥有 admin 角色，无变更")
            return 0

        user, temp_pw, exp = await provision_user(
            db, username=username, email=email, display_name=username, roles=["admin"]
        )
        print(f"[bootstrap] 已创建管理员 {username} (id={user.id})")
        if password:
            from app.core.crypto import hash_password

            cred_q = select(AuthCredential).where(
                AuthCredential.user_id == user.id, AuthCredential.auth_type == "password"
            )
            (await db.execute(cred_q)).scalar_one().password_hash = hash_password(password)
            await db.commit()
            print("[bootstrap] 初始密码已按 ADMIN_BOOTSTRAP_PASSWORD 设置；首登仍会要求修改")
        else:
            print(f"[bootstrap] 一次性初始密码: {temp_pw}\n[bootstrap] 过期时间: {exp.isoformat()}")
            print("[bootstrap] 该密码仅显示这一次，请立即转交并要求首登改密")
        return 0


async def main_async(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="auth-service 运维命令")
    boot = parser.add_subparsers(dest="command", required=True).add_parser(
        "bootstrap-admin", help="创建/补挂第一个管理员（幂等，不重置密码）"
    )
    boot.add_argument("--username", default=DEFAULT_ADMIN_USERNAME)
    boot.add_argument("--email", default=DEFAULT_ADMIN_EMAIL)

    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    if args.command != "bootstrap-admin":
        return 1
    password = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD", "").strip()
    if not password and sys.stdin.isatty():
        password = getpass.getpass("初始密码（不回显，留空则生成一次性临时密码）: ").strip()
        confirm = getpass.getpass("确认密码（直接回车表示使用一次性临时密码）: ").strip()
        if password and password != confirm:
            print("两次输入不一致", file=sys.stderr)
            return 2
    return await _run_bootstrap(args.username, args.email, password)


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(main_async(argv))


if __name__ == "__main__":
    sys.exit(main())
