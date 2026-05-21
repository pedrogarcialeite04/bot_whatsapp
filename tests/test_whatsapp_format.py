from app.services.whatsapp import (
    _budget_status,
    _progress_bar,
    format_greeting_response,
    format_report,
    format_transaction_response,
    format_unsupported_media_response,
)


def test_progress_bar():
    assert len(_progress_bar(50)) == 10
    assert "▇" in _progress_bar(100)


def test_budget_status_within():
    assert "✅" in _budget_status(1000, 5000)


def test_budget_status_over():
    assert "🚨" in _budget_status(6000, 5000)


def test_format_report_with_income():
    text = format_report(
        totals_by_category={"alimentacao": 200.0},
        grand_total=200.0,
        month_label="Maio 2026",
        budget_limit=5000.0,
        top_transaction_value=80.0,
        top_transaction_description="Mercado",
        total_income=3000.0,
    )
    assert "BALANÇO FINANCEIRO MENSAL" in text
    assert "Receitas" in text
    assert "Saldo do mês" in text
    assert "INSIGHTS" in text
    assert "▇" in text or "░" in text


def test_format_transaction_with_ctas():
    text = format_transaction_response(
        "expense", 45.0, "alimentacao", "Almoço", include_text_ctas=True
    )
    assert "Desfazer" in text
    assert "Corrigir" in text


def test_format_transaction_without_ctas():
    text = format_transaction_response(
        "expense", 45.0, "alimentacao", "Almoço", include_text_ctas=False
    )
    assert "botões" in text.lower()


def test_greeting_with_name():
    assert "Pedro" in format_greeting_response("Pedro Silva")


def test_unsupported_image():
    assert "imagens" in format_unsupported_media_response("image")
