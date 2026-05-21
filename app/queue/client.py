"""Cliente Redis para enfileiramento de jobs via arq."""

import logging
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.config import settings

logger = logging.getLogger(__name__)

_redis_pool: ArqRedis | None = None


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_redis_pool() -> ArqRedis:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = await create_pool(_redis_settings())
        logger.info("Pool Redis/arq inicializado")
    return _redis_pool


async def close_redis_pool() -> None:
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.close()
        _redis_pool = None
        logger.info("Pool Redis/arq encerrado")


async def enqueue_message_job(**kwargs: Any) -> str | None:
    """Enfileira processamento de mensagem. Retorna job_id ou None se falhar."""
    pool = await get_redis_pool()
    job = await pool.enqueue_job("process_incoming_message_task", **kwargs)
    if job:
        logger.info("Job enfileirado: id=%s wamid=%s", job.job_id, kwargs.get("wamid"))
        return job.job_id
    return None
