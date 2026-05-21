"""Rotas do Webhook — verificação Meta, assinatura HMAC e enfileiramento Redis."""

import json
import logging

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from app.config import settings
from app.queue.client import enqueue_message_job
from app.security.webhook import verify_webhook_signature

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook", tags=["webhook"])


@router.get("")
async def verify_webhook(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
) -> Response:
    if hub_mode == "subscribe" and hub_verify_token == settings.whatsapp_verify_token:
        logger.info("Webhook verificado com sucesso")
        return Response(content=hub_challenge or "", media_type="text/plain")

    logger.warning("Falha na verificação do webhook — mode=%s", hub_mode)
    return Response(content="Forbidden", status_code=403)


def _extract_message_data(body: dict) -> dict | None:
    try:
        entry = body.get("entry", [])
        if not entry:
            return None

        changes = entry[0].get("changes", [])
        if not changes:
            return None

        value = changes[0].get("value", {})
        messages = value.get("messages", [])
        if not messages:
            return None

        message = messages[0]
        contacts = value.get("contacts", [])
        contact_name = contacts[0].get("profile", {}).get("name") if contacts else None
        phone_number = contacts[0]["wa_id"] if contacts else message.get("from", "")

        wamid = message.get("id", "")
        msg_type = message.get("type", "")

        message_body: str | None = None
        media_id: str | None = None
        mime_type: str | None = None

        button_id: str | None = None
        message_kind = "text"

        if msg_type == "text":
            message_body = message.get("text", {}).get("body", "")
        elif msg_type == "audio":
            audio_info = message.get("audio", {})
            media_id = audio_info.get("id")
            mime_type = audio_info.get("mime_type", "audio/ogg")
            message_kind = "audio"
        elif msg_type == "interactive":
            interactive = message.get("interactive", {})
            message_kind = "interactive"
            if interactive.get("type") == "button_reply":
                reply = interactive.get("button_reply", {})
                button_id = reply.get("id")
                message_body = reply.get("title", "")
            elif interactive.get("type") == "list_reply":
                reply = interactive.get("list_reply", {})
                button_id = reply.get("id")
                message_body = reply.get("title", "")
            else:
                logger.info("Interactive não suportado: %s", interactive.get("type"))
                return None
        else:
            logger.info("Tipo de mídia não suportado: %s (wamid=%s)", msg_type, wamid)
            return {
                "wamid": wamid,
                "phone_number": phone_number,
                "message_body": None,
                "media_id": None,
                "mime_type": None,
                "display_name": contact_name,
                "message_kind": "unsupported",
                "button_id": None,
                "unsupported_type": msg_type,
            }

        return {
            "wamid": wamid,
            "phone_number": phone_number,
            "message_body": message_body,
            "media_id": media_id,
            "mime_type": mime_type,
            "display_name": contact_name,
            "message_kind": message_kind,
            "button_id": button_id,
            "unsupported_type": None,
        }
    except (IndexError, KeyError) as exc:
        logger.warning("Payload malformado: %s", exc)
        return None


@router.post("", status_code=200)
async def receive_webhook(request: Request) -> dict:
    raw_body = await request.body()

    if settings.webhook_signature_required:
        if not settings.whatsapp_app_secret:
            logger.error("WHATSAPP_APP_SECRET não configurado")
            return JSONResponse(status_code=500, content={"error": "misconfigured"})
        signature = request.headers.get("X-Hub-Signature-256")
        if not verify_webhook_signature(
            raw_body,
            signature,
            settings.whatsapp_app_secret,
        ):
            logger.error("Webhook rejeitado — assinatura inválida")
            return JSONResponse(status_code=401, content={"error": "invalid_signature"})

    body = json.loads(raw_body)
    message_data = _extract_message_data(body)

    if message_data is None:
        return {"status": "ignored"}

    logger.info(
        "Mensagem recebida — wamid=%s phone=%s audio=%s",
        message_data["wamid"],
        message_data["phone_number"],
        message_data["media_id"] is not None,
    )

    try:
        job_id = await enqueue_message_job(
            wamid=message_data["wamid"],
            phone_number=message_data["phone_number"],
            message_body=message_data["message_body"],
            media_id=message_data["media_id"],
            mime_type=message_data["mime_type"],
            display_name=message_data["display_name"],
            message_kind=message_data.get("message_kind", "text"),
            button_id=message_data.get("button_id"),
            unsupported_type=message_data.get("unsupported_type"),
        )
        if job_id is None:
            logger.error("Falha ao enfileirar job — wamid=%s", message_data["wamid"])
            return {"status": "queue_error"}
    except Exception:
        logger.exception("Redis indisponível — wamid=%s", message_data["wamid"])
        return {"status": "queue_unavailable"}

    return {"status": "queued", "job_id": job_id}
