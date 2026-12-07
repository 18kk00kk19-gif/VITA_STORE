"""add order customer fields (telegram user, address, comment)

Revision ID: b4f1c2d3e5a6
Revises: e20c54c74cc6
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b4f1c2d3e5a6"
down_revision: Union[str, Sequence[str], None] = "e20c54c74cc6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("telegram_user_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("telegram_username", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("address", sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column("comment", sa.String(length=500), nullable=True))
        batch_op.create_index("ix_orders_telegram_user_id", ["telegram_user_id"], unique=False)
        batch_op.create_index("ix_orders_status", ["status"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_index("ix_orders_status")
        batch_op.drop_index("ix_orders_telegram_user_id")
        batch_op.drop_column("comment")
        batch_op.drop_column("address")
        batch_op.drop_column("telegram_username")
        batch_op.drop_column("telegram_user_id")
