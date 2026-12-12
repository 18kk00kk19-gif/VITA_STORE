"""payment details, receipts from the mini app and tracking numbers

Revision ID: e8b4c6d0f3a5
Revises: d7f3a1c9e2b4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e8b4c6d0f3a5"
down_revision: Union[str, Sequence[str], None] = "d7f3a1c9e2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("tracking_number", sa.String(length=100), nullable=True))

    op.create_table(
        "shop_settings",
        sa.Column("key", sa.String(length=50), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )
    op.create_table(
        "order_receipts",
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("media_type", sa.String(length=50), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("order_receipts")
    op.drop_table("shop_settings")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("tracking_number")
