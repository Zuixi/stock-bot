"""FastAPI application factory and lifecycle management."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.mq import close_mq_connection, get_mq_channel
from app.core.redis import close_redis_pool, get_redis_pool

logging.basicConfig(
    level=logging.DEBUG if settings.app_debug else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

_SLOW_REQUEST_THRESHOLD_MS = 500.0


class ProcessTimeMiddleware:
    """Pure ASGI middleware adding X-Process-Time-Ms and logging slow requests."""

    def __init__(self, app: ASGIApp, slow_threshold_ms: float | None = None) -> None:
        self.app = app
        self.slow_threshold_ms = slow_threshold_ms

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                headers = MutableHeaders(scope=message)
                headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
                metric = f"app;dur={elapsed_ms:.1f}"
                existing = headers.get("Server-Timing")
                headers["Server-Timing"] = f"{existing}, {metric}" if existing else metric
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            threshold = (
                _SLOW_REQUEST_THRESHOLD_MS
                if self.slow_threshold_ms is None
                else self.slow_threshold_ms
            )
            if elapsed_ms >= threshold:
                logger.warning(
                    "slow request: %s %s %.1fms status=%s",
                    scope.get("method", ""),
                    scope.get("path", ""),
                    elapsed_ms,
                    status_code,
                )


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    for name, fn, msg in (
        ("Redis", get_redis_pool, "caching disabled"),
        ("RabbitMQ", get_mq_channel, "async tasks will queue locally"),
    ):
        try:
            await fn()
            logger.info("%s connected", name)
        except Exception as e:
            logger.warning("%s unavailable — %s: %s", name, msg, e)
    from app.services.data_init import maybe_seed_on_startup  # noqa: PLC0415

    await maybe_seed_on_startup()
    logger.info("Stock Bot API started (env=%s)", settings.app_env)
    try:
        yield
    finally:
        await close_redis_pool()
        await close_mq_connection()
        logger.info("Stock Bot API stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Stock Bot API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        description="A-share stock universe, quotes, features, and clustering.",
        lifespan=lifespan,
        default_response_class=ORJSONResponse,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(ProcessTimeMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_v1_router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "env": settings.app_env,
            "version": settings.app_version,
            "commit": settings.app_commit,
            "branch": settings.app_branch,
        }

    return app


app = create_app()
