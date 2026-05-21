import pytest

from app.schemas.extraction import TransactionType
from app.services.ai import parse_extraction_payload, sanitize_value


@pytest.mark.parametrize(
    "raw,expected",
    [
        (25.5, 25.5),
        ("25,50", 25.5),
        ("R$ 1.234,56", 1234.56),
        ("30", 30.0),
        (None, 0.0),
        ("sem valor", 0.0),
        (True, 0.0),
    ],
)
def test_sanitize_value(raw, expected):
    assert sanitize_value(raw) == pytest.approx(expected)


def test_parse_extraction_payload_complete():
    result = parse_extraction_payload(
        {
            "is_transaction": True,
            "transaction_type": "expense",
            "value": "45,90",
            "category": "alimentacao",
            "description": "Almoço",
            "is_report_request": False,
        }
    )
    assert result.is_transaction is True
    assert result.transaction_type == TransactionType.EXPENSE
    assert result.value == pytest.approx(45.9)
    assert result.category == "alimentacao"
    assert result.description == "Almoço"


def test_parse_extraction_payload_unknown_type():
    result = parse_extraction_payload(
        {
            "is_transaction": False,
            "transaction_type": "invalid",
            "value": 0,
            "category": "",
            "description": "",
            "is_report_request": True,
        }
    )
    assert result.transaction_type == TransactionType.UNKNOWN
    assert result.category == "outros"
