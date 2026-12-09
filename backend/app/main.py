"""FastAPI application factory and lifecycle management."""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.mq import close_mq_connection, get_mq_channel
from app.core.redis import close_redis_pool, get_redis_pool

logging.basicConfig(
    level=logging.DEBUG if settings.app_debug else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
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
        lifespan=_lifespan,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _observability_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        t0 = time.perf_counter()
        response = await call_next(request)
        dur_ms = (time.perf_counter() - t0) * 1000.0
        metric = f"app;dur={dur_ms:.1f}"
        existing = response.headers.get("Server-Timing")
        response.headers["Server-Timing"] = f"{existing}, {metric}" if existing else metric
        if dur_ms >= 500.0:
            logger.warning(
                "slow_request method=%s path=%s status=%d dur_ms=%.1f",
                request.method,
                request.url.path,
                response.status_code,
                dur_ms,
            )
        return response

    app.include_router(api_v1_router)

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {
            "status": "ok",
            "env": settings.app_env,
            "version": settings.app_version,
            "commit": settings.app_commit,
            "branch": settings.app_branch,
        }

    return app


app = create_app()
