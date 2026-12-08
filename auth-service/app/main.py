"""FastAPI application factory and middleware entrypoint for Auth Service."""

import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.internal import router as internal_router
from app.api.internal import system_router
from app.config import settings
from app.core.redis import close_redis

logger = logging.getLogger("auth_service")
_CODES = {
    401: "AUTH_UNAUTHORIZED",
    403: "AUTH_FORBIDDEN",
    404: "RESOURCE_NOT_FOUND",
    409: "RESOURCE_ALREADY_EXISTS",
    429: "RATE_LIMITED",
}


def _err(req: Request, status_code: int, code: str, msg: str, details: Any = None) -> JSONResponse:
    tid = getattr(req.state, "trace_id", f"req-{uuid.uuid4()}")
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": msg, "details": details, "trace_id": tid},
        headers={"X-Request-Id": tid},
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    yield
    await close_redis()


def create_app() -> FastAPI:
    app = FastAPI(title="Stock Bot Auth Service", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def trace_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        tid = request.headers.get("X-Request-Id") or f"req-{uuid.uuid4()}"
        request.state.trace_id = tid
        resp: Response = await call_next(request)
        resp.headers["X-Request-Id"] = tid
        return resp

    @app.exception_handler(HTTPException)
    async def http_exc(req: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            d = exc.detail
            return _err(
                req,
                exc.status_code,
                d.get("code", "HTTP_ERROR"),
                d.get("message", "请求处理失败"),
                d.get("details"),
            )
        return _err(
            req, exc.status_code, _CODES.get(exc.status_code, "HTTP_ERROR"), str(exc.detail)
        )

    @app.exception_handler(RequestValidationError)
    async def val_exc(req: Request, exc: RequestValidationError) -> JSONResponse:
        return _err(req, 422, "VALIDATION_ERROR", "请求参数校验失败", exc.errors())

    @app.exception_handler(Exception)
    async def any_exc(req: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled error [%s]: %s", getattr(req.state, "trace_id", ""), exc, exc_info=True
        )
        return _err(
            req,
            500,
            "INTERNAL_ERROR",
            "服务内部异常，请稍后重试",
            str(exc) if settings.debug else None,
        )

    for r in (system_router, auth_router, internal_router, admin_router):
        app.include_router(r)
    return app


app = create_app()
