"""Roteador de mensagens — decide como o bot reage sem chamar a LLM quando possível."""

import re
from dataclasses import dataclass
from enum import Enum

from app.constants.whatsapp_buttons import (
    BTN_CORRECT,
    BTN_HELP,
    BTN_REPORT,
    BTN_UNDO,
)
from app.schemas.inbound import InboundKind, InboundMessage
from app.services.ai import sanitize_value
from app.services.commands import CommandResult, CommandType, parse_command

_BUTTON_TO_COMMAND: dict[str, CommandType] = {
    BTN_UNDO: CommandType.DELETE_LAST,
    BTN_REPORT: CommandType.REPORT,
    BTN_HELP: CommandType.HELP,
    BTN_CORRECT: CommandType.CORRECT,
}

_GREETING_EXACT = frozenset({
    "oi", "olá", "ola", "hey", "hello", "hi", "eai", "e aí", "eae",
    "bom dia", "boa tarde", "boa noite", "salve", "fala", "opa",
})

_GREETING_PREFIXES = ("bom dia", "boa tarde", "boa noite", "oi ", "olá ", "ola ")

_BUDGET_PATTERNS = (
    re.compile(
        r"^(?:limite|orcamento|orçamento)(?:\s+mensal)?\s+(?:de\s+)?(?:r\$\s*)?([\d.,]+)\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^meu\s+limite(?:\s+mensal)?\s+(?:é|e|=)\s*(?:r\$\s*)?([\d.,]+)\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^definir\s+limite\s+(?:de\s+)?(?:r\$\s*)?([\d.,]+)\s*$",
        re.IGNORECASE,
    ),
)


class ReactionType(str, Enum):
    """Ação que o worker deve executar após resolver a entrada."""

    HELP = "help"
    REPORT = "report"
    DELETE_LAST = "delete_last"
    CORRECT = "correct"
    CORRECT_USAGE = "correct_usage"
    SET_BUDGET = "set_budget"
    GREETING = "greeting"
    UNSUPPORTED_MEDIA = "unsupported_media"
    FINANCIAL_LLM = "financial_llm"
    EMPTY = "empty"


@dataclass(frozen=True, slots=True)
class Reaction:
    type: ReactionType
    text: str = ""
    budget_limit: float | None = None


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _is_greeting(text: str) -> bool:
    normalized = _normalize(text)
    if not normalized:
        return False
    if normalized in _GREETING_EXACT:
        return True
    return any(normalized.startswith(p) for p in _GREETING_PREFIXES)


def _parse_budget_value(text: str) -> float | None:
    stripped = text.strip()
    for pattern in _BUDGET_PATTERNS:
        match = pattern.match(stripped)
        if match:
            value = sanitize_value(match.group(1))
            if value > 0:
                return value
    return None


def _command_to_reaction(cmd: CommandResult) -> Reaction:
    if cmd.command == CommandType.HELP:
        return Reaction(ReactionType.HELP)
    if cmd.command == CommandType.REPORT:
        return Reaction(ReactionType.REPORT)
    if cmd.command == CommandType.DELETE_LAST:
        return Reaction(ReactionType.DELETE_LAST)
    if cmd.command == CommandType.CORRECT:
        if cmd.payload:
            return Reaction(ReactionType.CORRECT, text=cmd.payload)
        return Reaction(ReactionType.CORRECT_USAGE)
    return Reaction(ReactionType.FINANCIAL_LLM, text=cmd.payload or "")


def resolve_reaction(inbound: InboundMessage) -> Reaction:
    """Determina a reação do bot com base no tipo e conteúdo da mensagem."""

    if inbound.kind == InboundKind.UNSUPPORTED:
        return Reaction(ReactionType.UNSUPPORTED_MEDIA)

    if inbound.kind == InboundKind.INTERACTIVE and inbound.button_id:
        cmd_type = _BUTTON_TO_COMMAND.get(inbound.button_id)
        if cmd_type == CommandType.DELETE_LAST:
            return Reaction(ReactionType.DELETE_LAST)
        if cmd_type == CommandType.REPORT:
            return Reaction(ReactionType.REPORT)
        if cmd_type == CommandType.HELP:
            return Reaction(ReactionType.HELP)
        if cmd_type == CommandType.CORRECT:
            return Reaction(ReactionType.CORRECT_USAGE)

    text = (inbound.text or "").strip()
    if not text:
        return Reaction(ReactionType.EMPTY)

    budget = _parse_budget_value(text)
    if budget is not None:
        return Reaction(ReactionType.SET_BUDGET, budget_limit=budget)

    cmd = parse_command(text)
    if cmd.command != CommandType.NONE:
        return _command_to_reaction(cmd)

    if _is_greeting(text):
        return Reaction(ReactionType.GREETING)

    return Reaction(ReactionType.FINANCIAL_LLM, text=text)
