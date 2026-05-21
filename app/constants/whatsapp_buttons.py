"""IDs estáveis dos botões interativos — mapeados no message_router."""

BTN_UNDO = "btn_undo"
BTN_CORRECT = "btn_correct"
BTN_REPORT = "btn_report"
BTN_HELP = "btn_help"

# Títulos WhatsApp: máximo 20 caracteres por botão
TRANSACTION_REPLY_BUTTONS: tuple[tuple[str, str], ...] = (
    (BTN_UNDO, "Desfazer"),
    (BTN_CORRECT, "Corrigir"),
    (BTN_REPORT, "Relatório"),
)

HELP_REPLY_BUTTONS: tuple[tuple[str, str], ...] = (
    (BTN_REPORT, "Relatório"),
    (BTN_UNDO, "Desfazer"),
    (BTN_CORRECT, "Corrigir"),
)
