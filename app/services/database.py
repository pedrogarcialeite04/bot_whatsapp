"""Serviço de Banco de Dados — usuários, idempotência, transações e orçamento."""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import extract, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import async_session
from app.models.processed_message import ProcessedMessage
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.extraction import ExtractionResult

logger = logging.getLogger(__name__)

CORRECTION_WINDOW_MINUTES = 30


def _to_decimal(value: float) -> Decimal:
    return Decimal(str(round(value, 2)))


async def get_or_create_user(
    session: AsyncSession,
    phone_number: str,
    display_name: str | None = None,
) -> User:
    stmt = select(User).where(User.phone_number == phone_number)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()

    if user:
        if display_name and not user.display_name:
            user.display_name = display_name
        return user

    user = User(
        phone_number=phone_number,
        display_name=display_name,
        timezone=settings.default_timezone,
    )
    session.add(user)
    await session.flush()
    logger.info("Novo usuário criado: phone=%s", phone_number)
    return user


def get_user_now(user: User) -> datetime:
    tz = ZoneInfo(user.timezone or settings.default_timezone)
    return datetime.now(tz)


def get_budget_limit_for_category(user: User, category: str) -> float:
    """Limite por categoria (JSON do usuário) ou limite mensal global do usuário/env."""
    cat = category.lower().strip()
    if user.category_budget_limits and cat in user.category_budget_limits:
        return float(user.category_budget_limits[cat])
    if user.monthly_budget_limit is not None:
        return float(user.monthly_budget_limit)
    return settings.monthly_budget_limit


async def is_message_completed(wamid: str) -> bool:
    async with async_session() as session:
        result = await session.execute(
            select(ProcessedMessage.id)
            .where(ProcessedMessage.wamid == wamid, ProcessedMessage.status == "completed")
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


async def mark_message_completed(wamid: str, phone_number: str) -> None:
    async with async_session() as session:
        async with session.begin():
            existing = await session.execute(
                select(ProcessedMessage).where(ProcessedMessage.wamid == wamid).limit(1)
            )
            record = existing.scalar_one_or_none()
            if record:
                record.status = "completed"
                return

            session.add(
                ProcessedMessage(
                    wamid=wamid,
                    phone_number=phone_number,
                    status="completed",
                )
            )
            try:
                await session.flush()
            except IntegrityError:
                pass


async def persist_transaction(
    wamid: str,
    phone_number: str,
    extraction: ExtractionResult,
    original_text: str,
    source: str = "text",
    display_name: str | None = None,
) -> tuple[Transaction | None, bool]:
    """Persiste transação. Retorna (transaction, is_duplicate)."""
    async with async_session() as session:
        async with session.begin():
            await get_or_create_user(session, phone_number, display_name)

            existing = await session.execute(
                select(Transaction.id).where(Transaction.wamid == wamid).limit(1)
            )
            if existing.scalar_one_or_none() is not None:
                logger.warning("Transação duplicada ignorada: wamid=%s", wamid)
                return None, True

            transaction = Transaction(
                wamid=wamid,
                phone_number=phone_number,
                transaction_type=extraction.transaction_type.value,
                value=_to_decimal(extraction.value),
                category=extraction.category.lower().strip(),
                description=extraction.description,
                original_text=original_text,
                source=source,
            )
            session.add(transaction)
            try:
                await session.flush()
            except IntegrityError:
                logger.warning("Race de idempotência na transação: wamid=%s", wamid)
                return None, True

    logger.info(
        "Transação persistida: wamid=%s, tipo=%s, valor=%s, categoria=%s",
        wamid,
        extraction.transaction_type.value,
        transaction.value,
        extraction.category,
    )
    return transaction, False


async def delete_last_transaction(phone_number: str) -> Transaction | None:
    """Remove o lançamento mais recente do usuário."""
    async with async_session() as session:
        async with session.begin():
            stmt = (
                select(Transaction)
                .where(Transaction.phone_number == phone_number)
                .order_by(Transaction.created_at.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            tx = result.scalar_one_or_none()
            if tx is None:
                return None
            await session.delete(tx)
            await session.flush()
            return tx


async def check_budget_alert(
    phone_number: str,
    category: str,
) -> str | None:
    async with async_session() as session:
        user_stmt = select(User).where(User.phone_number == phone_number)
        user_result = await session.execute(user_stmt)
        user = user_result.scalar_one_or_none()

        if user is None:
            user = User(phone_number=phone_number, timezone=settings.default_timezone)
            now = datetime.now(ZoneInfo(settings.default_timezone))
            limit = settings.monthly_budget_limit
        else:
            now = get_user_now(user)
            limit = get_budget_limit_for_category(user, category)

        cat = category.lower().strip()
        stmt = (
            select(func.coalesce(func.sum(Transaction.value), 0))
            .where(
                Transaction.phone_number == phone_number,
                Transaction.transaction_type == "expense",
                Transaction.category == cat,
                extract("month", Transaction.created_at) == now.month,
                extract("year", Transaction.created_at) == now.year,
            )
        )
        result = await session.execute(stmt)
        total = float(result.scalar_one())

    if total > limit:
        alert = (
            f"🚨 *Orçamento Estourado!*\n"
            f"Você já gastou R$ {total:,.2f} em _{category.capitalize()}_ este mês.\n"
            f"Seu limite é R$ {limit:,.2f}."
        )
        logger.warning(
            "Alerta de orçamento: phone=%s, categoria=%s, total=%.2f, limite=%.2f",
            phone_number,
            category,
            total,
            limit,
        )
        return alert
    return None


async def correct_last_transaction(
    phone_number: str,
    extraction: ExtractionResult,
) -> tuple[dict[str, str | float] | None, Transaction | None, str | None]:
    """Corrige a última transação do usuário dentro da janela de edição.

    Returns:
        (old_data, updated_transaction, error_key)
        error_key: ``None`` em sucesso, ``"no_transactions"`` ou ``"expired"``.
    """
    async with async_session() as session:
        async with session.begin():
            stmt = (
                select(Transaction)
                .where(Transaction.phone_number == phone_number)
                .order_by(Transaction.created_at.desc())
                .limit(1)
            )
            result = await session.execute(stmt)
            tx = result.scalar_one_or_none()

            if tx is None:
                return None, None, "no_transactions"

            cutoff = datetime.now(ZoneInfo("UTC")) - timedelta(
                minutes=CORRECTION_WINDOW_MINUTES
            )
            tx_created = tx.created_at
            if tx_created.tzinfo is None:
                tx_created = tx_created.replace(tzinfo=ZoneInfo("UTC"))
            if tx_created < cutoff:
                return None, None, "expired"

            old_data: dict[str, str | float] = {
                "value": float(tx.value),
                "category": tx.category,
                "description": tx.description,
                "transaction_type": tx.transaction_type,
            }

            if extraction.value > 0:
                tx.value = _to_decimal(extraction.value)
            if extraction.category and extraction.category.lower().strip() != "outros":
                tx.category = extraction.category.lower().strip()
            if extraction.description:
                tx.description = extraction.description
            if extraction.transaction_type.value != "unknown":
                tx.transaction_type = extraction.transaction_type.value

            await session.flush()
            return old_data, tx, None


@dataclass
class MonthlyReportData:
    """Dados consolidados do relatório mensal avançado."""

    totals_by_category: dict[str, float] = field(default_factory=dict)
    grand_total: float = 0.0
    total_income: float = 0.0
    month_label: str = ""
    budget_limit: float = 0.0
    top_transaction_value: float | None = None
    top_transaction_description: str | None = None


async def set_user_monthly_budget(phone_number: str, limit: float) -> float:
    """Define o limite mensal do usuário. Retorna o valor persistido."""
    async with async_session() as session:
        async with session.begin():
            user = await get_or_create_user(session, phone_number)
            user.monthly_budget_limit = round(limit, 2)
            await session.flush()
            return float(user.monthly_budget_limit)


_MONTH_NAMES = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
    5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
    9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
}


async def get_monthly_report(phone_number: str) -> MonthlyReportData:
    """Retorna dados completos para o relatório mensal avançado."""
    async with async_session() as session:
        user_stmt = select(User).where(User.phone_number == phone_number)
        user_result = await session.execute(user_stmt)
        user = user_result.scalar_one_or_none()
        now = get_user_now(user) if user else datetime.now(ZoneInfo(settings.default_timezone))

        month_label = f"{_MONTH_NAMES[now.month]} {now.year}"

        if user and user.monthly_budget_limit is not None:
            budget_limit = float(user.monthly_budget_limit)
        else:
            budget_limit = settings.monthly_budget_limit

        month_filter = [
            Transaction.phone_number == phone_number,
            Transaction.transaction_type == "expense",
            extract("month", Transaction.created_at) == now.month,
            extract("year", Transaction.created_at) == now.year,
        ]

        cat_stmt = (
            select(Transaction.category, func.sum(Transaction.value))
            .where(*month_filter)
            .group_by(Transaction.category)
            .order_by(func.sum(Transaction.value).desc())
        )
        cat_result = await session.execute(cat_stmt)
        cat_rows = cat_result.all()

        top_stmt = (
            select(Transaction.value, Transaction.description)
            .where(*month_filter)
            .order_by(Transaction.value.desc())
            .limit(1)
        )
        top_result = await session.execute(top_stmt)
        top_row = top_result.one_or_none()

        income_stmt = (
            select(func.coalesce(func.sum(Transaction.value), 0))
            .where(
                Transaction.phone_number == phone_number,
                Transaction.transaction_type == "income",
                extract("month", Transaction.created_at) == now.month,
                extract("year", Transaction.created_at) == now.year,
            )
        )
        income_result = await session.execute(income_stmt)
        total_income = float(income_result.scalar_one())

    totals: dict[str, float] = {}
    grand_total = 0.0
    for cat, total in cat_rows:
        totals[cat] = float(total)
        grand_total += float(total)

    return MonthlyReportData(
        totals_by_category=totals,
        grand_total=grand_total,
        total_income=total_income,
        month_label=month_label,
        budget_limit=budget_limit,
        top_transaction_value=float(top_row[0]) if top_row else None,
        top_transaction_description=str(top_row[1]) if top_row else None,
    )
