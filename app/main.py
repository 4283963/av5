from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from loguru import logger

from app.config import get_settings
from app.database import db_manager
from app.middleware import register_middlewares
from app.routers import api_router


def configure_logging() -> None:
    settings = get_settings()

    logger.remove()
    logger.add(
        sys.stdout,
        level=settings.app.log_level.upper(),
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
        "<level>{message}</level>",
        enqueue=True,
    )

    logger.add(
        "logs/app_{time:YYYY-MM-DD}.log",
        level=settings.app.log_level.upper(),
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message}",
        rotation="00:00",
        retention="30 days",
        compression="zip",
        enqueue=True,
    )

    logger.add(
        "logs/error_{time:YYYY-MM-DD}.log",
        level="ERROR",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message}",
        rotation="00:00",
        retention="30 days",
        compression="zip",
        enqueue=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()

    logger.info(f"Starting Payment Gateway in {settings.app.env} environment")
    logger.info(f"API version: {getattr(sys.modules['app'], '__version__', 'unknown')}")

    if settings.is_testing or settings.is_development:
        logger.info("Development/Testing mode: Creating database tables")
        db_manager.create_tables()

    logger.info("Payment Gateway started successfully")

    if not settings.is_testing:
        from app.scheduler import reconciliation_scheduler
        await reconciliation_scheduler.start()

    yield

    if not settings.is_testing:
        from app.scheduler import reconciliation_scheduler
        await reconciliation_scheduler.stop()

    logger.info("Shutting down Payment Gateway...")
    try:
        import asyncio
        loop = asyncio.get_running_loop()
        if loop.is_running() and not get_settings().is_testing:
            loop.create_task(db_manager._async_engine.dispose())  # type: ignore[union-attr]
            if db_manager._sync_engine:
                db_manager._sync_engine.dispose()
        else:
            db_manager.dispose()
    except RuntimeError:
        db_manager.dispose()
    logger.info("Payment Gateway shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Unified Payment Gateway API",
        description="聚合支付网关 - 对接支付宝和微信支付",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
    )

    register_middlewares(app)

    app.include_router(api_router)

    @app.get("/health", summary="健康检查")
    async def health_check() -> dict[str, str]:
        return {"status": "healthy", "service": "payment-gateway"}

    return app


app = create_app()


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=settings.is_development,
        workers=1 if settings.is_development else 4,
    )


if __name__ == "__main__":
    main()
