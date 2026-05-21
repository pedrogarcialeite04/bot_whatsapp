"""Rate limiting por número de telefone via Redis."""

import logging
import time

from app.config import settings
from app.queue.client import get_redis_pool

logger = logging.getLogger(__name__)

RATE_KEY_PREFIX = "ratelimit:phone:"


async def is_rate_limited(phone_number: str) -> bool:
    """Retorna True se o número excedeu o limite de mensagens por minuto."""
    if settings.rate_limit_per_minute <= 0:
        return False

    key = f"{RATE_KEY_PREFIX}{phone_number}"
    window = 60

    try:
        pool = await get_redis_pool()
        count = await pool.incr(key)
        if count == 1:
            await pool.expire(key, window)

        if count > settings.rate_limit_per_minute:
            logger.warning(
                "Rate limit excedido: phone=%s count=%d limite=%d",
                phone_number,
                count,
                settings.rate_limit_per_minute,
            )
            return True
        return False
    except Exception:
        logger.exception("Falha no rate limit — permitindo mensagem (fail-open)")
        return False


async def rate_limit_retry_after(phone_number: str) -> int:
    """Segundos até a janela de rate limit expirar (estimativa)."""
    try:
        pool = await get_redis_pool()
        key = f"{RATE_KEY_PREFIX}{phone_number}"
        ttl = await pool.ttl(key)
        return max(ttl, 1) if ttl and ttl > 0 else 60
    except Exception:
        return 60
