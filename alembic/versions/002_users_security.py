"""users, processed_messages e value como numeric

Revision ID: 002_users_security
Revises: 001_initial
Create Date: 2026-05-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "002_users_security"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("phone_number", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="America/Sao_Paulo"),
        sa.Column("monthly_budget_limit", sa.Float(), nullable=True),
        sa.Column("category_budget_limits", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("phone_number"),
    )
    op.create_index("ix_users_phone_number", "users", ["phone_number"], unique=True)

    op.create_table(
        "processed_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("wamid", sa.String(128), nullable=False),
        sa.Column("phone_number", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="completed"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wamid"),
    )
    op.create_index("ix_processed_messages_wamid", "processed_messages", ["wamid"], unique=True)

    op.alter_column(
        "transactions",
        "value",
        existing_type=sa.Float(),
        type_=sa.Numeric(14, 2),
        postgresql_using="value::numeric(14,2)",
    )

    op.create_index("ix_transactions_phone_created", "transactions", ["phone_number", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_transactions_phone_created", table_name="transactions")
    op.alter_column(
        "transactions",
        "value",
        existing_type=sa.Numeric(14, 2),
        type_=sa.Float(),
        postgresql_using="value::double precision",
    )
    op.drop_index("ix_processed_messages_wamid", table_name="processed_messages")
    op.drop_table("processed_messages")
    op.drop_index("ix_users_phone_number", table_name="users")
    op.drop_table("users")
