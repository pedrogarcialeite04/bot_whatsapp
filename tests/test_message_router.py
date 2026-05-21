from app.constants.whatsapp_buttons import BTN_CORRECT, BTN_REPORT, BTN_UNDO
from app.schemas.inbound import InboundKind, InboundMessage
from app.services.message_router import ReactionType, resolve_reaction


def _inbound(**kwargs) -> InboundMessage:
    defaults = {
        "wamid": "wamid.1",
        "phone_number": "5511999999999",
        "kind": InboundKind.TEXT,
        "text": "",
    }
    defaults.update(kwargs)
    return InboundMessage(**defaults)


def test_button_undo():
    r = resolve_reaction(_inbound(kind=InboundKind.INTERACTIVE, button_id=BTN_UNDO))
    assert r.type == ReactionType.DELETE_LAST


def test_button_report():
    r = resolve_reaction(_inbound(kind=InboundKind.INTERACTIVE, button_id=BTN_REPORT))
    assert r.type == ReactionType.REPORT


def test_button_correct_usage():
    r = resolve_reaction(_inbound(kind=InboundKind.INTERACTIVE, button_id=BTN_CORRECT))
    assert r.type == ReactionType.CORRECT_USAGE


def test_greeting():
    r = resolve_reaction(_inbound(text="oi"))
    assert r.type == ReactionType.GREETING


def test_budget_command():
    r = resolve_reaction(_inbound(text="limite 5000"))
    assert r.type == ReactionType.SET_BUDGET
    assert r.budget_limit == 5000.0


def test_budget_command_with_currency():
    r = resolve_reaction(_inbound(text="meu limite é R$ 3.500,00"))
    assert r.type == ReactionType.SET_BUDGET
    assert r.budget_limit == 3500.0


def test_financial_llm():
    r = resolve_reaction(_inbound(text="gastei 50 no mercado"))
    assert r.type == ReactionType.FINANCIAL_LLM
    assert r.text == "gastei 50 no mercado"


def test_unsupported_media():
    r = resolve_reaction(
        _inbound(kind=InboundKind.UNSUPPORTED, unsupported_type="image")
    )
    assert r.type == ReactionType.UNSUPPORTED_MEDIA


def test_correct_with_payload():
    r = resolve_reaction(_inbound(text="corrigir gastei 45 no almoço"))
    assert r.type == ReactionType.CORRECT
    assert "gastei" in r.text


def test_empty():
    r = resolve_reaction(_inbound(text="   "))
    assert r.type == ReactionType.EMPTY
