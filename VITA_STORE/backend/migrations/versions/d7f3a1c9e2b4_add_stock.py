"""stock: product quantity and the flag that an order item has taken it

Revision ID: d7f3a1c9e2b4
Revises: c5a2d9e7f1b3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d7f3a1c9e2b4"
down_revision: Union[str, Sequence[str], None] = "c5a2d9e7f1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Пустой остаток — учёт выключен: существующие товары продаются как раньше.
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(sa.Column("stock", sa.Integer(), nullable=True))

    with op.batch_alter_table("order_items") as batch_op:
        batch_op.add_column(
            sa.Column("stock_taken", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_column("stock_taken")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_column("stock")
