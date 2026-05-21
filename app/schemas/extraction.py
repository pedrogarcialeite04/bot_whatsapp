from enum import Enum
from pydantic import BaseModel, Field


class TransactionType(str, Enum):
    EXPENSE = "expense"
    INCOME = "income"
    UNKNOWN = "unknown"


class ExtractionResult(BaseModel):
    """Contrato rígido de saída da LLM — qualquer desvio é rejeitado."""

    is_transaction: bool = Field(
        description="true se a mensagem contém um lançamento financeiro (gasto ou ganho)"
    )
    transaction_type: TransactionType = Field(
        description="Tipo da transação: expense, income ou unknown"
    )
    value: float = Field(
        default=0.0,
        description="Valor numérico da transação (0 se não for transação)",
    )
    category: str = Field(
        default="geral",
        description="Categoria do gasto/ganho: transporte, alimentacao, lazer, moradia, saude, educacao, salario, etc.",
    )
    description: str = Field(
        default="",
        description="Descrição curta da transação extraída da mensagem",
    )
    is_report_request: bool = Field(
        default=False,
        description="true se o usuário está pedindo um resumo ou relatório dos gastos",
    )
