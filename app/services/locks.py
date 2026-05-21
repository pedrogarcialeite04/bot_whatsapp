"""Locks distribuídos via Redis para evitar processamento paralelo do mesmo wamid."""

import logging

from app.queue.client import get_redis_pool

logger = logging.getLogger(__name__)

LOCK_PREFIX = "lock:processing:"
LOCK_TTL_SECONDS = 300


async def acquire_processing_lock(wamid: str) -> bool:
    """True se adquiriu o lock; False se outro worker já está processando."""
    try:
        pool = await get_redis_pool()
        key = f"{LOCK_PREFIX}{wamid}"
        acquired = await pool.set(key, "1", ex=LOCK_TTL_SECONDS, nx=True)
        return bool(acquired)
    except Exception:
        logger.exception("Falha ao adquirir lock — permitindo processamento")
        return True


async def release_processing_lock(wamid: str) -> None:
    try:
        pool = await get_redis_pool()
        await pool.delete(f"{LOCK_PREFIX}{wamid}")
    except Exception:
        logger.exception("Falha ao liberar lock — wamid=%s", wamid)
