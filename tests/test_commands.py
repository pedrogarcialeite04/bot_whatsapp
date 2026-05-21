from app.services.commands import CommandResult, CommandType, parse_command


def test_parse_help():
    assert parse_command("ajuda") == CommandResult(CommandType.HELP)
    assert parse_command("/help") == CommandResult(CommandType.HELP)


def test_parse_report():
    assert parse_command("relatório") == CommandResult(CommandType.REPORT)
    assert parse_command("resumo") == CommandResult(CommandType.REPORT)


def test_parse_delete():
    assert parse_command("apagar último") == CommandResult(CommandType.DELETE_LAST)
    assert parse_command("desfazer") == CommandResult(CommandType.DELETE_LAST)


def test_parse_delete_standalone():
    assert parse_command("apagar") == CommandResult(CommandType.DELETE_LAST)
    assert parse_command("/apagar") == CommandResult(CommandType.DELETE_LAST)


def test_parse_correct_with_payload():
    result = parse_command("corrigir gastei 45 no almoço")
    assert result.command == CommandType.CORRECT
    assert result.payload == "gastei 45 no almoço"


def test_parse_correct_without_payload():
    result = parse_command("corrigir")
    assert result.command == CommandType.CORRECT
    assert result.payload is None


def test_parse_correct_preserves_original_case():
    result = parse_command("Corrigir Gastei 100 no Jantar")
    assert result.command == CommandType.CORRECT
    assert result.payload == "Gastei 100 no Jantar"


def test_parse_none():
    assert parse_command("gastei 50 no mercado") == CommandResult(CommandType.NONE)


def test_parse_budget_not_command():
    """Orçamento é tratado pelo message_router, não pelo parse_command."""
    assert parse_command("limite 5000").command == CommandType.NONE
