"""Serviço de IA — Extração estruturada via Groq (Llama 3.3 70B)."""

import json
import logging
import re
from typing import Any

from groq import APIStatusError, AsyncGroq, RateLimitError

from app.clients.groq_client import get_groq_client
from app.config import settings
from app.exceptions import AIRateLimitError
from app.schemas.extraction import ExtractionResult, TransactionType

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Você é um assistente financeiro pessoal integrado ao WhatsApp.
Sua ÚNICA tarefa é analisar a mensagem do usuário e extrair dados financeiros estruturados.

REGRAS RÍGIDAS:
1. Se a mensagem descreve um gasto ou recebimento, defina is_transaction=true.
2. Classifique transaction_type como "expense" (gasto), "income" (ganho) ou "unknown".
3. Extraia o valor numérico exato em "value" como número (não string). Se não houver valor claro, use 0.
4. Categorize em: transporte, alimentacao, lazer, moradia, saude, educacao, salario, investimento, vestuario, tecnologia, servicos, outros.
5. Gere uma descrição curta e clara em "description".
6. Se o usuário pedir relatório, resumo, extrato ou balanço, defina is_report_request=true.
7. Se a mensagem não tiver relação com finanças, retorne is_transaction=false e is_report_request=false.
8. NUNCA invente valores ou categorias que não estejam na mensagem.

RESPONDA APENAS com um JSON válido (sem markdown, sem texto extra) neste formato exato:
{
  "is_transaction": boolean,
  "transaction_type": "expense" | "income" | "unknown",
  "value": number,
  "category": string,
  "description": string,
  "is_report_request": boolean
}
"""


def _is_rate_limit_error(exc: Exception) -> bool:
    if isinstance(exc, RateLimitError):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code == 429:
        return True
    return False


def sanitize_value(raw: Any) -> float:
    """Converte valor da LLM para float seguro antes da persistência."""
    if raw is None:
        return 0.0
    if isinstance(raw, bool):
        return 0.0
    if isinstance(raw, (int, float)):
        return max(0.0, float(raw))
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        cleaned = cleaned.replace("r$", "").replace(" ", "")
        if "," in cleaned and "." in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        cleaned = re.sub(r"[^\d.]", "", cleaned)
        try:
            return max(0.0, float(cleaned))
        except ValueError:
            return 0.0
    return 0.0


def parse_extraction_payload(parsed: dict[str, Any]) -> ExtractionResult:
    """Valida e normaliza o JSON retornado pela LLM."""
    tx_type_raw = str(parsed.get("transaction_type", "unknown")).lower().strip()
    try:
        tx_type = TransactionType(tx_type_raw)
    except ValueError:
        tx_type = TransactionType.UNKNOWN

    return ExtractionResult(
        is_transaction=bool(parsed.get("is_transaction", False)),
        transaction_type=tx_type,
        value=sanitize_value(parsed.get("value", 0)),
        category=str(parsed.get("category", "outros")).strip() or "outros",
        description=str(parsed.get("description", "")).strip(),
        is_report_request=bool(parsed.get("is_report_request", False)),
    )


async def extract_financial_data(user_message: str) -> ExtractionResult:
    """Envia a mensagem para o Llama 3.3 na Groq e retorna dados estruturados."""
    logger.info("Extraindo dados financeiros da mensagem: '%s'", user_message[:100])
    client: AsyncGroq = get_groq_client()

    try:
        response = await client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=512,
        )

        raw_content = response.choices[0].message.content
        if not raw_content:
            raise ValueError("Resposta vazia da LLM")

        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            logger.error("JSON malformado da LLM: %s", raw_content[:200])
            raise ValueError("JSON malformado retornado pela LLM") from exc

        if not isinstance(parsed, dict):
            raise ValueError("Resposta da LLM não é um objeto JSON")

        result = parse_extraction_payload(parsed)

        logger.info(
            "Extração concluída: is_tx=%s, tipo=%s, valor=%.2f, cat=%s",
            result.is_transaction,
            result.transaction_type,
            result.value,
            result.category,
        )
        return result

    except Exception as exc:
        if _is_rate_limit_error(exc):
            logger.warning("Rate limit Groq na extração")
            raise AIRateLimitError("Groq") from exc
        logger.exception("Falha na extração via LLM")
        raise
