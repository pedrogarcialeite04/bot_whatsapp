"""Serviço WhatsApp — envio, leitura, typing e retry para erros transitórios."""

import logging

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.clients.http import get_http_client
from app.config import settings
from app.constants.whatsapp_buttons import HELP_REPLY_BUTTONS, TRANSACTION_REPLY_BUTTONS

logger = logging.getLogger(__name__)

def _messages_url() -> str:
    return f"{settings.whatsapp_api_base}/{settings.whatsapp_phone_number_id}/messages"


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return isinstance(exc, (httpx.TimeoutException, httpx.ConnectError))


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=1, max=30),
    retry=retry_if_exception(_is_retryable),
    reraise=True,
)
async def _api_request(method: str, url: str, **kwargs) -> httpx.Response:
    client = get_http_client()
    resp = await getattr(client, method)(url, **kwargs)
    resp.raise_for_status()
    return resp


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.whatsapp_access_token}",
        "Content-Type": "application/json",
    }


async def mark_message_as_read(message_id: str, show_typing: bool = True) -> None:
    """Marca mensagem como lida e opcionalmente exibe indicador de digitação."""
    url = _messages_url()
    payload: dict = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": message_id,
    }
    if show_typing:
        payload["typing_indicator"] = {"type": "text"}

    try:
        await _api_request("post", url, json=payload, headers=_headers())
        logger.debug("Mensagem marcada como lida: %s", message_id)
    except Exception:
        logger.warning("Falha ao marcar como lida (não-crítico): %s", message_id)


async def send_text_message(to: str, body: str) -> None:
    url = _messages_url()
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "text",
        "text": {"preview_url": False, "body": body},
    }

    try:
        await _api_request("post", url, json=payload, headers=_headers())
        logger.info("Mensagem enviada com sucesso para %s", to)
    except httpx.HTTPStatusError as exc:
        logger.error(
            "Falha ao enviar mensagem para %s — status=%d body=%s",
            to,
            exc.response.status_code,
            exc.response.text,
        )
        raise
    except Exception:
        logger.exception("Erro inesperado ao enviar mensagem para %s", to)
        raise


async def send_reply_buttons(
    to: str,
    body: str,
    buttons: tuple[tuple[str, str], ...],
) -> None:
    """Envia mensagem interativa com até 3 botões de resposta rápida."""
    if not buttons or len(buttons) > 3:
        raise ValueError("WhatsApp exige entre 1 e 3 botões de resposta")

    url = _messages_url()
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": body[:1024]},
            "action": {
                "buttons": [
                    {
                        "type": "reply",
                        "reply": {"id": btn_id, "title": title[:20]},
                    }
                    for btn_id, title in buttons
                ],
            },
        },
    }
    await _api_request("post", url, json=payload, headers=_headers())
    logger.info("Botões interativos enviados para %s", to)


async def send_user_message(
    to: str,
    body: str,
    *,
    buttons: tuple[tuple[str, str], ...] | None = None,
) -> None:
    """Envia texto ou botões; faz fallback para texto se botões falharem."""
    if buttons and settings.whatsapp_interactive_buttons:
        try:
            await send_reply_buttons(to, body, buttons)
            return
        except Exception:
            logger.warning(
                "Falha nos botões interativos — fallback para texto (phone=%s)",
                to,
                exc_info=True,
            )
    await send_text_message(to, body)


async def send_transaction_confirmation(to: str, body: str) -> None:
    await send_user_message(to, body, buttons=TRANSACTION_REPLY_BUTTONS)


async def send_help_with_actions(to: str, body: str) -> None:
    await send_user_message(to, body, buttons=HELP_REPLY_BUTTONS)


def format_transaction_response(
    tx_type: str,
    value: float,
    category: str,
    description: str,
    budget_alert: str | None = None,
    *,
    include_text_ctas: bool = True,
) -> str:
    emoji = "💸" if tx_type == "expense" else "💰"
    tipo_label = "Gasto" if tx_type == "expense" else "Receita"

    lines = [
        f"{emoji} *{tipo_label} registrado!*",
        "────────────────────",
        f"📝 *Descrição:* {description}",
        f"💵 *Valor:* R$ {value:,.2f}",
        f"🏷️ *Categoria:* {category.capitalize()}",
    ]

    if budget_alert:
        lines.extend(["", budget_alert])

    if include_text_ctas:
        lines.extend([
            "",
            "────────────────────",
            "⚡ *Ações rápidas:*",
            '• Toque em *Desfazer*, *Corrigir* ou *Relatório* abaixo',
            '• Ou digite: _"desfazer"_ / _"corrigir gastei 50 no jantar"_',
        ])
    else:
        lines.extend(["", "👇 Use os botões abaixo para agir rapidamente."])

    return "\n".join(lines)


def _progress_bar(percentage: float, width: int = 10) -> str:
    filled = min(width, round(percentage / 100 * width))
    return "▇" * filled + "░" * (width - filled)


def _budget_status(grand_total: float, budget_limit: float) -> str:
    if budget_limit <= 0:
        return "ℹ️ Sem limite definido"
    ratio = grand_total / budget_limit
    if ratio <= 0.8:
        return "Dentro do esperado ✅"
    if ratio <= 1.0:
        return "Atenção ⚠️"
    return "Orçamento Estourado 🚨"


def format_report(
    totals_by_category: dict[str, float],
    grand_total: float,
    month_label: str,
    budget_limit: float = 0.0,
    top_transaction_value: float | None = None,
    top_transaction_description: str | None = None,
    total_income: float = 0.0,
) -> str:
    lines = [
        f"📊 *BALANÇO FINANCEIRO MENSAL — {month_label}*",
        "────────────────────────────────",
        f"💰 *Total de Despesas:* R$ {grand_total:,.2f}",
    ]

    if total_income > 0:
        lines.append(f"💵 *Total de Receitas:* R$ {total_income:,.2f}")
        balance = total_income - grand_total
        emoji = "✅" if balance >= 0 else "⚠️"
        lines.append(f"📉 *Saldo do mês:* R$ {balance:,.2f} {emoji}")

    if budget_limit > 0:
        lines.append(f"🎯 *Limite do Orçamento:* R$ {budget_limit:,.2f}")
        lines.append(f"📈 *Status:* {_budget_status(grand_total, budget_limit)}")

    lines.extend(["", "🗂️ *GASTOS POR CATEGORIA*"])

    sorted_cats = sorted(totals_by_category.items(), key=lambda x: x[1], reverse=True)
    for cat, total in sorted_cats:
        pct = (total / grand_total * 100) if grand_total > 0 else 0
        lines.append(f"• *{cat.capitalize()}*: R$ {total:,.2f} (_{pct:.0f}%_)")
        lines.append(f"  `{_progress_bar(pct)}`")

    top_category = sorted_cats[0] if sorted_cats else None

    lines.extend(["", "🔍 *INSIGHTS DO MÊS*"])

    if top_category:
        lines.append(
            f"• 🔺 *Maior ralo financeiro:* Você gastou mais com "
            f"*{top_category[0].capitalize()}*, totalizando R$ {top_category[1]:,.2f}."
        )

    if top_transaction_value is not None and top_transaction_description:
        lines.append(
            f"• 💸 *Maior despesa única:* O maior gasto registrado foi de "
            f'R$ {top_transaction_value:,.2f} em "{top_transaction_description}".'
        )

    lines.extend([
        "",
        "────────────────────────────────",
        '💡 *Dica:* Para ajustar qualquer lançamento incorreto, responda com "corrigir [novo lançamento]".',
    ])

    return "\n".join(lines)


def format_processing_response() -> str:
    return "⏳ Sua mensagem anterior ainda está sendo processada. Aguarde um instante."


def format_duplicate_response() -> str:
    return "✅ Essa mensagem já foi processada anteriormente. Nada a fazer!"


def format_delete_response(tx) -> str:
    return (
        "🗑️ *Último lançamento removido*\n\n"
        f"📝 {tx.description}\n"
        f"💵 R$ {float(tx.value):,.2f}\n"
        f"🏷️ {tx.category.capitalize()}"
    )


def format_no_transaction_to_delete() -> str:
    return "ℹ️ Você ainda não tem lançamentos para apagar."


def format_greeting_response(display_name: str | None = None) -> str:
    nome = f" {display_name.split()[0]}" if display_name else ""
    return (
        f"👋 Olá{nome}! Sou seu *assistente financeiro* no WhatsApp.\n\n"
        "Me conte um gasto ou receita em texto ou áudio:\n"
        '• _"Gastei 45 no almoço"_\n'
        '• _"Recebi 3000 de salário"_\n\n'
        "Comandos: `relatório` · `apagar` · `corrigir [texto]` · `ajuda`"
    )


def format_non_financial_response() -> str:
    return (
        "🤔 Não identifiquei um lançamento financeiro nessa mensagem.\n\n"
        "Tente algo como:\n"
        '• _"Gastei 45 reais no almoço"_\n'
        '• _"Recebi 3000 de salário"_\n'
        '• _"Me mostra o relatório do mês"_\n\n'
        "Também aceito áudios! 🎙️\n"
        "Digite *ajuda* para ver todos os comandos."
    )


def format_unsupported_media_response(media_type: str) -> str:
    labels = {
        "image": "imagens",
        "video": "vídeos",
        "document": "documentos",
        "sticker": "figurinhas",
        "location": "localização",
        "contacts": "contatos",
    }
    label = labels.get(media_type, media_type)
    return (
        f"📎 No momento não processo *{label}*.\n\n"
        "Envie sua movimentação em *texto* ou *áudio* 🎙️\n"
        "Ex: _\"Gastei 30 no mercado\"_"
    )


def format_budget_set_response(limit: float) -> str:
    return (
        "🎯 *Orçamento mensal atualizado!*\n\n"
        f"Seu limite agora é *R$ {limit:,.2f}* por mês.\n"
        "Você será alertado no relatório e ao registrar gastos."
    )


def format_rate_limit_message(retry_after: int) -> str:
    return (
        f"⏳ Você enviou muitas mensagens em pouco tempo.\n"
        f"Aguarde *{retry_after}s* e tente novamente."
    )


def format_ai_rate_limit_message() -> str:
    return (
        "⏳ O serviço de inteligência artificial está com muitas requisições agora.\n"
        "Aguarde *alguns segundos* e envie sua mensagem novamente."
    )


def format_correction_response(
    old_data: dict[str, str | float],
    updated_tx,
) -> str:
    return (
        "✏️ *Lançamento corrigido!*\n"
        "────────────────────\n"
        "📌 *Antes:*\n"
        f"  📝 {old_data['description']}\n"
        f"  💵 R$ {float(old_data['value']):,.2f}\n"
        f"  🏷️ {str(old_data['category']).capitalize()}\n"
        "\n"
        "📌 *Depois:*\n"
        f"  📝 {updated_tx.description}\n"
        f"  💵 R$ {float(updated_tx.value):,.2f}\n"
        f"  🏷️ {updated_tx.category.capitalize()}\n"
        "────────────────────\n"
        "✅ Alteração salva com sucesso."
    )


def format_correction_expired() -> str:
    return (
        "⏰ *Tempo de edição expirado.*\n\n"
        "Só é possível corrigir lançamentos feitos nos últimos *30 minutos*.\n"
        "Se necessário, apague com *desfazer* e registre novamente."
    )


def format_no_transaction_to_correct() -> str:
    return "ℹ️ Não há lançamentos recentes para corrigir."


def format_correction_usage() -> str:
    return (
        "✏️ Para corrigir, envie o comando seguido da nova descrição.\n\n"
        "_Exemplo:_\n"
        '• _"corrigir gastei 45 no almoço"_\n'
        '• _"corrigir valor para 50"_'
    )
