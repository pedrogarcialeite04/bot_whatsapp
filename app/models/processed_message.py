import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.transaction import Base


class ProcessedMessage(Base):
    """Registro de idempotência para todo webhook processado (não só transações)."""

    __tablename__ = "processed_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    wamid: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
