"""Ponto de entrada FastAPI — Assistente Financeiro WhatsApp."""

import logging

from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.clients.http import close_http_client, init_http_client
from app.config import settings
from app.database import check_db_health, init_db
from app.queue.client import close_redis_pool, get_redis_pool
from app.routes.webhook import router as webhook_router

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def _init_sentry() -> None:
    if not settings.sentry_dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            integrations=[
                FastApiIntegration(),
                LoggingIntegration(level=logging.INFO, event_level=logging.ERROR),
            ],
            traces_sample_rate=0.1,
            environment="production",
        )
        logger.info("Sentry inicializado")
    except Exception:
        logger.exception("Falha ao inicializar Sentry")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    _init_sentry()
    logger.info("Inicializando aplicação...")
    await init_db()
    await init_http_client()
    await get_redis_pool()
    logger.info("Aplicação pronta.")
    yield
    await close_http_client()
    await close_redis_pool()
    logger.info("Aplicação encerrada.")


app = FastAPI(
    title="Assistente Financeiro WhatsApp",
    description="Backend para assistente financeiro pessoal via WhatsApp Cloud API",
    version="2.0.0",
    lifespan=lifespan,
)

app.include_router(webhook_router)


@app.get("/health")
async def health_check() -> JSONResponse:
    db_ok = await check_db_health()
    redis_ok = False
    try:
        pool = await get_redis_pool()
        await pool.ping()
        redis_ok = True
    except Exception:
        logger.warning("Redis indisponível no health check")

    if db_ok and redis_ok:
        return JSONResponse(
            status_code=200,
            content={
                "status": "healthy",
                "service": "whatsapp-financial-assistant",
                "database": "connected",
                "redis": "connected",
            },
        )

    return JSONResponse(
        status_code=503,
        content={
            "status": "degraded",
            "service": "whatsapp-financial-assistant",
            "database": "connected" if db_ok else "unreachable",
            "redis": "connected" if redis_ok else "unreachable",
        },
    )
