"""Configuração do worker arq — processamento persistente via Redis."""

import logging

from arq.connections import RedisSettings

from app.clients.http import close_http_client, init_http_client
from app.config import settings
from app.database import init_db
from app.workers.message_processor import process_incoming_message

logger = logging.getLogger(__name__)


async def process_incoming_message_task(ctx: dict, **kwargs) -> None:
    """Task enfileirada pelo webhook."""
    await process_incoming_message(**kwargs)


async def startup(ctx: dict) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    await init_db()
    await init_http_client()
    logger.info("Worker arq iniciado")


async def shutdown(ctx: dict) -> None:
    await close_http_client()
    logger.info("Worker arq encerrado")


class WorkerSettings:
    functions = [process_incoming_message_task]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = settings.arq_max_jobs
    job_timeout = settings.arq_job_timeout
    on_startup = startup
    on_shutdown = shutdown
    health_check_interval = 30
