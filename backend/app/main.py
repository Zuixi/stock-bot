"""FastAPI application factory and lifecycle management."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.mq import close_mq_connection, get_mq_channel
from app.core.redis import close_redis_pool, get_redis_pool

logging.basicConfig(
    level=logging.DEBUG if settings.app_debug else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Stock Bot API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        description="A-share stock universe, quotes, features, and clustering.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_v1_router)

    @app.on_event("startup")
    async def startup() -> None:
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

    @app.on_event("shutdown")
    async def shutdown() -> None:
        await close_redis_pool()
        await close_mq_connection()
        logger.info("Stock Bot API stopped")

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {
            "status": "ok",
            "env": settings.app_env,
            "version": settings.app_version,
            "commit": settings.app_commit,
        }

    return app


app = create_app()
