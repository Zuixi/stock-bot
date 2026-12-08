"""Declarative route-registration and error-mapping helpers for API v1 routers."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable
from datetime import date
from typing import Any, TypeVar

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, DateQ, DbDep, DimQ, Lim100
from app.core.exceptions import not_found_response

_T = TypeVar("_T")


def bind_get(
    router: APIRouter, ns: dict[str, Any], path: str, name: str, ep: Any, resp: Any
) -> Any:
    ep.__name__ = name
    ns[name] = ep
    router.add_api_route(path, ep, methods=["GET"], response_model=resp, name=name)
    return ep


async def or_400(coro: Awaitable[_T], detail: str) -> _T:
    try:
        return await coro
    except ValueError as exc:
        raise HTTPException(400, str(exc) or detail) from None


async def _chk(coro: Awaitable[Any], kind: str, ident: str) -> Any:
    if (res := await coro) is None:
        raise not_found_response(kind, ident)
    return res


def _resolve(ctx: dict[str, Any], expr: str) -> Any:
    if expr == "list[dict]":
        return list[dict]
    return ctx[expr] if "." not in expr else getattr(ctx[expr.split(".")[0]], expr.split(".", 1)[1])


def _make_ep(kind: str, mod: Any, fn: str, mdl: Any, fl: str, rng: str) -> Any:
    il, val, kw, wdb = "l" in fl, "v" in fl, "k" in fl, "d" in fl
    if kind == "cache" and wdb:

        async def _ep(cache: CacheDep, db: DbDep) -> Any:
            res = await getattr(mod, fn)(db, cache)
            return [mdl.model_validate(r) for r in res] if il else res
    elif kind == "cache":

        async def _ep(cache: CacheDep) -> Any:  # type: ignore[misc]
            res = await (getattr(mod, fn)(cache=cache) if kw else getattr(mod, fn)(cache))
            return [mdl(**r) for r in res] if il else (mdl.model_validate(res) if val else res)
    elif kind == "day404":

        async def _ep(cache: CacheDep, db: DbDep, day: DateQ = None) -> Any:  # type: ignore[misc]
            out = await (
                getattr(mod, fn)(db, cache, day) if wdb else getattr(mod, fn)(cache=cache, day=day)
            )
            if out is None:
                raise HTTPException(404, "该日没有完整行情")
            return out if wdb else mdl.model_validate(out)
    elif kind == "dim":

        async def _ep(cache: CacheDep, category: DimQ = "industry") -> Any:  # type: ignore[misc]
            return mdl.model_validate(await getattr(mod, fn)(category, cache=cache))
    elif kind in ("days", "limit"):
        d, lo, hi = (int(x) for x in rng.split(":"))
        if kind == "days":

            async def _ep(cache: CacheDep, days: int = Query(default=d, ge=lo, le=hi)) -> Any:  # type: ignore[misc]
                res = await getattr(mod, fn)(cache, days)
                return [mdl(**r) for r in res] if il else mdl.model_validate(res)
        else:

            async def _ep(  # type: ignore[misc]
                cache: CacheDep, db: DbDep, limit: int = Query(default=d, ge=lo, le=hi)
            ) -> Any:
                return await getattr(mod, fn)(db, cache, limit)
    elif kind == "sym":

        async def _ep(exchange: str, symbol: str, db: DbDep, cache: CacheDep) -> Any:  # type: ignore[misc]
            return await _chk(
                getattr(mod, fn)(db, cache, exchange, symbol), rng, f"{exchange}/{symbol}"
            )
    elif kind == "sym_d":

        async def _ep(  # type: ignore[misc]
            exchange: str,
            symbol: str,
            db: DbDep,
            cache: CacheDep,
            start: date | None = None,
            end: date | None = None,
        ) -> Any:
            return await _chk(
                getattr(mod, fn)(db, cache, exchange, symbol, start, end),
                rng,
                f"{exchange}/{symbol}",
            )
    elif kind == "sym_f":

        async def _ep(  # type: ignore[misc]
            exchange: str,
            symbol: str,
            db: DbDep,
            cache: CacheDep,
            window_days: int = 60,
            start: date | None = None,
            end: date | None = None,
        ) -> Any:
            c = getattr(mod, fn)(db, cache, exchange, symbol, window_days, start, end)
            return await _chk(c, rng, f"{exchange}/{symbol}")
    elif kind == "sym_w":

        async def _ep(  # type: ignore[misc]
            exchange: str, symbol: str, db: DbDep, cache: CacheDep, window_days: int = 60
        ) -> Any:
            return await _chk(
                getattr(mod, fn)(db, cache, exchange, symbol, window_days),
                rng,
                f"{exchange}/{symbol}",
            )
    elif kind == "dlist" and rng == "range":

        async def _ep(  # type: ignore[misc]
            cache: CacheDep,
            start: str | None = None,
            end: str | None = None,
            symbol: str | None = None,
            limit: Lim100 = 30,
        ) -> Any:
            c = getattr(mod, fn)(cache, start, end, symbol, limit)
            return [mdl(**r) for r in await or_400(c, "start/end must be ISO format")]
    elif kind == "dlist":

        async def _ep(  # type: ignore[misc]
            cache: CacheDep, date: str | None = None, symbol: str | None = None, limit: Lim100 = 15
        ) -> Any:
            f = getattr(mod, fn)
            c = f(cache, date, symbol, limit) if rng == "sym" else f(cache, date, limit, symbol)
            return [mdl(**r) for r in await or_400(c, "date must be ISO format")]
    else:

        async def _ep(run_id: uuid.UUID, db: DbDep, cache: CacheDep) -> Any:  # type: ignore[misc]
            c = getattr(mod, fn)(db, cache, run_id)
            return await (_chk(c, rng, str(run_id)) if rng != "-" else c)

    return _ep


def mount_gets(router: APIRouter, ns: dict[str, Any], ctx: dict[str, Any], table: str) -> None:
    """Register simple GET routes from a whitespace table."""
    for raw in table.strip().splitlines():
        if not (parts := raw.split()):
            continue
        kind, path, name, target, mspec, *rest = parts
        mk, fn = target.split(".", 1)
        mod, fn, mdl = ctx[mk], fn or name, _resolve(ctx, mspec)
        fl = rest[-1] if rest and rest[-1] != "-" else ""
        rng = rest[0] if len(rest) > 1 else ""
        resp: Any = list[mdl] if "l" in fl else mdl  # type: ignore[valid-type]
        bind_get(router, ns, path, name, _make_ep(kind, mod, fn, mdl, fl, rng), resp)
