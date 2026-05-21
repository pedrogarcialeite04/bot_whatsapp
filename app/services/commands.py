"""Parser de comandos explícitos — evita chamada à LLM em ações determinísticas."""

import re
from dataclasses import dataclass
from enum import Enum


class CommandType(str, Enum):
    NONE = "none"
    HELP = "help"
    REPORT = "report"
    DELETE_LAST = "delete_last"
    CORRECT = "correct"


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Resultado do parse de comando com payload opcional (usado por 'corrigir')."""

    command: CommandType
    payload: str | None = None


_HELP_PATTERNS = frozenset({
    "ajuda", "/ajuda", "help", "/help", "?", "comandos", "/comandos",
})

_REPORT_PATTERNS = frozenset({
    "relatorio", "relatório", "/relatorio", "/relatório",
    "resumo", "/resumo", "extrato", "/extrato", "balanco", "balanço",
    "me mostra o relatorio", "me mostra o relatório",
    "relatorio do mes", "relatório do mês",
})

_DELETE_PATTERNS = frozenset({
    "apagar", "/apagar", "apagar ultimo", "apagar último",
    "desfazer", "/desfazer", "desfazer ultimo", "desfazer último",
    "cancelar ultimo", "cancelar último", "remover ultimo", "remover último",
})

_CORRECT_PREFIX = "corrigir"


def parse_command(text: str) -> CommandResult:
    """Identifica comandos explícitos antes da extração via LLM."""
    normalized = re.sub(r"\s+", " ", text.strip().lower())

    if normalized in _HELP_PATTERNS:
        return CommandResult(CommandType.HELP)
    if normalized in _REPORT_PATTERNS:
        return CommandResult(CommandType.REPORT)
    if normalized in _DELETE_PATTERNS:
        return CommandResult(CommandType.DELETE_LAST)

    if normalized == _CORRECT_PREFIX or normalized.startswith(f"{_CORRECT_PREFIX} "):
        raw_payload = text.strip()[len(_CORRECT_PREFIX) :].strip()
        return CommandResult(CommandType.CORRECT, raw_payload or None)

    return CommandResult(CommandType.NONE)


def format_help_message() -> str:
    return (
        "👋 *Assistente Financeiro — Ajuda*\n\n"
        "*Registrar gastos/receitas:*\n"
        '• _"Gastei 45 reais no almoço"_\n'
        '• _"Recebi 3000 de salário"_\n'
        "• Envie um *áudio* com o lançamento 🎙️\n\n"
        "*Comandos rápidos:*\n"
        "• `relatório` — balanço avançado do mês\n"
        "• `apagar` ou botão *Desfazer* — remove o último lançamento\n"
        "• `corrigir [texto]` ou botão *Corrigir* — edita o último (30 min)\n"
        "• `limite 5000` — define seu orçamento mensal\n"
        "• `ajuda` — esta mensagem\n\n"
        "_Exemplo de correção:_\n"
        '• _"corrigir gastei 45 no almoço"_\n\n'
        "Use os *botões* abaixo da mensagem quando aparecerem."
    )
