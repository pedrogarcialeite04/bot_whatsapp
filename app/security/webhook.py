"""Validação de assinatura do webhook da Meta (X-Hub-Signature-256)."""

import hashlib
import hmac
import logging

logger = logging.getLogger(__name__)


def verify_webhook_signature(payload: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Valida HMAC SHA-256 enviado pela Meta no header X-Hub-Signature-256.

    Formato esperado do header: ``sha256=<hex_digest>``
    """
    if not signature_header:
        logger.warning("Webhook sem header X-Hub-Signature-256")
        return False

    if not signature_header.startswith("sha256="):
        logger.warning("Formato de assinatura inválido: %s", signature_header[:20])
        return False

    received = signature_header[7:]
    expected = hmac.new(
        app_secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(received, expected):
        logger.warning("Assinatura do webhook não confere")
        return False

    return True
