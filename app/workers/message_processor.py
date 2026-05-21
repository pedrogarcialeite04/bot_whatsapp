"""Worker de processamento — roteamento de reações, comandos e IA."""

import logging

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import settings
from app.exceptions import AIRateLimitError
from app.schemas.inbound import InboundKind, InboundMessage
from app.services.ai import extract_financial_data
from app.services.commands import format_help_message
from app.services.database import (
    check_budget_alert,
    correct_last_transaction,
    delete_last_transaction,
    get_monthly_report,
    is_message_completed,
    mark_message_completed,
    persist_transaction,
    set_user_monthly_budget,
)
from app.services.locks import acquire_processing_lock, release_processing_lock
from app.services.media import is_audio_message, process_audio_message
from app.services.message_router import Reaction, ReactionType, resolve_reaction
from app.services.rate_limit import is_rate_limited, rate_limit_retry_after
from app.services.whatsapp import (
    format_ai_rate_limit_message,
    format_budget_set_response,
    format_correction_expired,
    format_correction_response,
    format_correction_usage,
    format_delete_response,
    format_duplicate_response,
    format_greeting_response,
    format_no_transaction_to_correct,
    format_no_transaction_to_delete,
    format_non_financial_response,
    format_processing_response,
    format_rate_limit_message,
    format_report,
    format_transaction_response,
    format_unsupported_media_response,
    mark_message_as_read,
    send_help_with_actions,
    send_text_message,
    send_transaction_confirmation,
    send_user_message,
)

logger = logging.getLogger(__name__)


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=20),
    retry=retry_if_exception_type((OSError, ConnectionError)),
    reraise=True,
)
async def _safe_send_message(phone_number: str, body: str) -> None:
    await send_text_message(phone_number, body)


async def _finalize(wamid: str, phone_number: str) -> None:
    await mark_message_completed(wamid, phone_number)


def _build_inbound(
    wamid: str,
    phone_number: str,
    message_body: str | None,
    media_id: str | None,
    mime_type: str | None,
    display_name: str | None,
    message_kind: str = "text",
    button_id: str | None = None,
    unsupported_type: str | None = None,
) -> InboundMessage:
    kind_map = {
        "text": InboundKind.TEXT,
        "audio": InboundKind.AUDIO,
        "interactive": InboundKind.INTERACTIVE,
        "unsupported": InboundKind.UNSUPPORTED,
    }
    return InboundMessage(
        wamid=wamid,
        phone_number=phone_number,
        kind=kind_map.get(message_kind, InboundKind.TEXT),
        text=message_body or "",
        media_id=media_id,
        mime_type=mime_type,
        display_name=display_name,
        button_id=button_id,
        unsupported_type=unsupported_type,
    )


async def process_incoming_message(
    wamid: str,
    phone_number: str,
    message_body: str | None,
    media_id: str | None,
    mime_type: str | None,
    display_name: str | None = None,
    message_kind: str = "text",
    button_id: str | None = None,
    unsupported_type: str | None = None,
) -> None:
    try:
        logger.info(
            "=== Processamento: wamid=%s phone=%s kind=%s ===",
            wamid,
            phone_number,
            message_kind,
        )

        if await is_message_completed(wamid):
            logger.info("Mensagem já concluída (idempotência): wamid=%s", wamid)
            await _safe_send_message(phone_number, format_duplicate_response())
            return

        if not await acquire_processing_lock(wamid):
            logger.info("Mensagem em processamento paralelo: wamid=%s", wamid)
            await _safe_send_message(phone_number, format_processing_response())
            return

        await mark_message_as_read(wamid, show_typing=True)

        if await is_rate_limited(phone_number):
            retry_after = await rate_limit_retry_after(phone_number)
            await _safe_send_message(phone_number, format_rate_limit_message(retry_after))
            await _finalize(wamid, phone_number)
            return

        inbound = _build_inbound(
            wamid=wamid,
            phone_number=phone_number,
            message_body=message_body,
            media_id=media_id,
            mime_type=mime_type,
            display_name=display_name,
            message_kind=message_kind,
            button_id=button_id,
            unsupported_type=unsupported_type,
        )

        if inbound.kind == InboundKind.AUDIO and inbound.media_id:
            logger.info("Áudio detectado — transcrição")
            try:
                transcribed = await process_audio_message(
                    inbound.media_id,
                    inbound.mime_type or "audio/ogg",
                )
                inbound = InboundMessage(
                    wamid=inbound.wamid,
                    phone_number=inbound.phone_number,
                    kind=InboundKind.TEXT,
                    text=transcribed,
                    display_name=inbound.display_name,
                )
            except AIRateLimitError:
                logger.warning("Rate limit Groq na transcrição — wamid=%s", wamid)
                await _safe_send_message(phone_number, format_ai_rate_limit_message())
                await _finalize(wamid, phone_number)
                return
            except Exception:
                logger.exception("Falha na transcrição — wamid=%s", wamid)
                await _safe_send_message(
                    phone_number,
                    "⚠️ Não consegui processar seu áudio. Poderia enviar como texto?",
                )
                await _finalize(wamid, phone_number)
                return

        reaction = resolve_reaction(inbound)
        await _dispatch_reaction(
            wamid=wamid,
            phone_number=phone_number,
            reaction=reaction,
            inbound=inbound,
            display_name=display_name,
            source="audio" if media_id and is_audio_message(mime_type) else "text",
        )

    except Exception:
        logger.exception("Erro fatal no worker — wamid=%s", wamid)
        try:
            await send_text_message(
                phone_number,
                "⚠️ Desculpe, ocorreu um erro inesperado. Tente novamente em instantes.",
            )
            await _finalize(wamid, phone_number)
        except Exception:
            logger.exception("Falha no fallback de erro — phone=%s", phone_number)
    finally:
        await release_processing_lock(wamid)


async def _dispatch_reaction(
    *,
    wamid: str,
    phone_number: str,
    reaction: Reaction,
    inbound: InboundMessage,
    display_name: str | None,
    source: str,
) -> None:
    """Executa a reação resolvida e finaliza a mensagem."""

    match reaction.type:
        case ReactionType.EMPTY:
            logger.warning("Mensagem vazia: wamid=%s", wamid)
            await _finalize(wamid, phone_number)
            return

        case ReactionType.UNSUPPORTED_MEDIA:
            media = inbound.unsupported_type or "arquivo"
            await _safe_send_message(
                phone_number,
                format_unsupported_media_response(media),
            )
            await _finalize(wamid, phone_number)
            return

        case ReactionType.GREETING:
            await send_help_with_actions(
                phone_number,
                format_greeting_response(display_name),
            )
            await _finalize(wamid, phone_number)
            return

        case ReactionType.HELP:
            await send_help_with_actions(phone_number, format_help_message())
            await _finalize(wamid, phone_number)
            return

        case ReactionType.REPORT:
            await _handle_report(phone_number)
            await _finalize(wamid, phone_number)
            return

        case ReactionType.DELETE_LAST:
            await _handle_delete_last(phone_number)
            await _finalize(wamid, phone_number)
            return

        case ReactionType.CORRECT_USAGE:
            await _safe_send_message(phone_number, format_correction_usage())
            await _finalize(wamid, phone_number)
            return

        case ReactionType.CORRECT:
            await _handle_correct(phone_number, reaction.text)
            await _finalize(wamid, phone_number)
            return

        case ReactionType.SET_BUDGET:
            await _handle_set_budget(phone_number, reaction.budget_limit or 0)
            await _finalize(wamid, phone_number)
            return

        case ReactionType.FINANCIAL_LLM:
            await _handle_financial_llm(
                wamid=wamid,
                phone_number=phone_number,
                text=reaction.text,
                display_name=display_name,
                source=source,
            )
            return

    await _finalize(wamid, phone_number)


async def _handle_financial_llm(
    *,
    wamid: str,
    phone_number: str,
    text: str,
    display_name: str | None,
    source: str,
) -> None:
    try:
        extraction = await extract_financial_data(text)
    except AIRateLimitError:
        logger.warning("Rate limit Groq na extração — wamid=%s", wamid)
        await _safe_send_message(phone_number, format_ai_rate_limit_message())
        await _finalize(wamid, phone_number)
        return
    except Exception:
        logger.exception("Falha na extração LLM — wamid=%s", wamid)
        await _safe_send_message(
            phone_number,
            "⚠️ Tive um problema ao interpretar sua mensagem. Tente novamente em instantes.",
        )
        await _finalize(wamid, phone_number)
        return

    if extraction.is_report_request:
        await _handle_report(phone_number)
        await _finalize(wamid, phone_number)
        return

    if extraction.is_transaction and extraction.value > 0:
        transaction, is_duplicate = await persist_transaction(
            wamid=wamid,
            phone_number=phone_number,
            extraction=extraction,
            original_text=text,
            source=source,
            display_name=display_name,
        )

        if is_duplicate or transaction is None:
            await _safe_send_message(phone_number, format_duplicate_response())
            await _finalize(wamid, phone_number)
            return

        budget_alert = None
        if extraction.transaction_type.value == "expense":
            try:
                budget_alert = await check_budget_alert(
                    phone_number=phone_number,
                    category=extraction.category,
                )
            except Exception:
                logger.exception("Falha ao verificar orçamento (não-crítico)")

        use_buttons = settings.whatsapp_interactive_buttons
        response = format_transaction_response(
            tx_type=extraction.transaction_type.value,
            value=float(extraction.value),
            category=extraction.category,
            description=extraction.description,
            budget_alert=budget_alert,
            include_text_ctas=not use_buttons,
        )
        await send_transaction_confirmation(phone_number, response)
        await _finalize(wamid, phone_number)
        return

    await _safe_send_message(phone_number, format_non_financial_response())
    await _finalize(wamid, phone_number)


async def _handle_report(phone_number: str) -> None:
    try:
        report = await get_monthly_report(phone_number)
        if not report.totals_by_category and report.total_income <= 0:
            response = "📊 Você ainda não tem movimentações registradas neste mês!"
        else:
            response = format_report(
                totals_by_category=report.totals_by_category,
                grand_total=report.grand_total,
                month_label=report.month_label,
                budget_limit=report.budget_limit,
                top_transaction_value=report.top_transaction_value,
                top_transaction_description=report.top_transaction_description,
                total_income=report.total_income,
            )
    except Exception:
        logger.exception("Falha ao gerar relatório — phone=%s", phone_number)
        response = "⚠️ Não consegui gerar o relatório agora. Tente novamente."
    await send_user_message(phone_number, response)


async def _handle_delete_last(phone_number: str) -> None:
    try:
        tx = await delete_last_transaction(phone_number)
        if tx is None:
            response = format_no_transaction_to_delete()
        else:
            response = format_delete_response(tx)
    except Exception:
        logger.exception("Falha ao apagar último — phone=%s", phone_number)
        response = "⚠️ Não consegui apagar o lançamento. Tente novamente."
    await _safe_send_message(phone_number, response)


async def _handle_correct(phone_number: str, payload: str) -> None:
    if not payload.strip():
        await _safe_send_message(phone_number, format_correction_usage())
        return

    try:
        extraction = await extract_financial_data(payload)
    except AIRateLimitError:
        logger.warning("Rate limit Groq na correção — phone=%s", phone_number)
        await _safe_send_message(phone_number, format_ai_rate_limit_message())
        return
    except Exception:
        logger.exception("Falha na extração LLM para correção — phone=%s", phone_number)
        await _safe_send_message(
            phone_number,
            "⚠️ Não consegui interpretar a correção. Tente novamente.",
        )
        return

    try:
        old_data, updated_tx, error = await correct_last_transaction(
            phone_number, extraction
        )
    except Exception:
        logger.exception("Falha ao corrigir transação — phone=%s", phone_number)
        await _safe_send_message(
            phone_number,
            "⚠️ Não consegui aplicar a correção. Tente novamente.",
        )
        return

    if error == "no_transactions":
        await _safe_send_message(phone_number, format_no_transaction_to_correct())
        return
    if error == "expired":
        await _safe_send_message(phone_number, format_correction_expired())
        return

    response = format_correction_response(old_data, updated_tx)  # type: ignore[arg-type]
    await send_user_message(phone_number, response)


async def _handle_set_budget(phone_number: str, limit: float) -> None:
    try:
        saved = await set_user_monthly_budget(phone_number, limit)
        await _safe_send_message(phone_number, format_budget_set_response(saved))
    except Exception:
        logger.exception("Falha ao definir orçamento — phone=%s", phone_number)
        await _safe_send_message(
            phone_number,
            "⚠️ Não consegui salvar seu limite. Tente: _limite 5000_",
        )
