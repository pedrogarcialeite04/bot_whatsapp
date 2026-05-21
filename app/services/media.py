"""Serviço de Mídia — Download de áudio do WhatsApp + Transcrição via Groq Whisper."""

import io
import logging

from groq import APIStatusError, RateLimitError

from app.clients.groq_client import get_groq_client
from app.clients.http import get_http_client
from app.config import settings
from app.exceptions import AIRateLimitError

logger = logging.getLogger(__name__)

SUPPORTED_AUDIO_MIMES = {"audio/ogg", "audio/mp4", "audio/mpeg", "audio/amr"}


def is_audio_message(mime_type: str | None) -> bool:
    if not mime_type:
        return False
    return mime_type.lower() in SUPPORTED_AUDIO_MIMES


def _is_rate_limit_error(exc: Exception) -> bool:
    if isinstance(exc, RateLimitError):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code == 429:
        return True
    return False


async def download_media(media_id: str) -> bytes:
    """Baixa um arquivo de mídia do WhatsApp Cloud API em dois passos."""
    headers = {"Authorization": f"Bearer {settings.whatsapp_access_token}"}
    media_url_endpoint = f"{settings.whatsapp_api_base}/{media_id}"
    client = get_http_client()

    logger.info("Obtendo URL de mídia para media_id=%s", media_id)
    meta_resp = await client.get(media_url_endpoint, headers=headers)
    meta_resp.raise_for_status()
    download_url: str = meta_resp.json()["url"]

    logger.info("Baixando binário de mídia")
    media_resp = await client.get(download_url, headers=headers)
    media_resp.raise_for_status()

    logger.info("Download concluído — %d bytes recebidos", len(media_resp.content))
    return media_resp.content


async def transcribe_audio(audio_bytes: bytes, mime_type: str = "audio/ogg") -> str:
    """Envia o áudio para Whisper (Groq) e retorna a transcrição."""
    ext_map = {
        "audio/ogg": "ogg",
        "audio/mp4": "mp4",
        "audio/mpeg": "mp3",
        "audio/amr": "amr",
    }
    extension = ext_map.get(mime_type.lower(), "ogg")
    filename = f"audio.{extension}"

    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = filename

    logger.info(
        "Enviando áudio para Groq Whisper (tamanho=%d bytes, tipo=%s)",
        len(audio_bytes),
        mime_type,
    )

    client = get_groq_client()

    try:
        transcription = await client.audio.transcriptions.create(
            model=settings.groq_whisper_model,
            file=audio_file,
            language="pt",
            response_format="text",
        )
    except Exception as exc:
        if _is_rate_limit_error(exc):
            logger.warning("Rate limit Groq na transcrição")
            raise AIRateLimitError("Groq") from exc
        raise

    text = transcription.strip() if isinstance(transcription, str) else str(transcription).strip()
    logger.info("Transcrição concluída: '%s'", text[:120])
    return text


async def process_audio_message(media_id: str, mime_type: str) -> str:
    """Pipeline completo: download + transcrição."""
    audio_bytes = await download_media(media_id)
    return await transcribe_audio(audio_bytes, mime_type)
