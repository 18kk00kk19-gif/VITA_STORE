"""sizes, VK Market link, bot orders (VK user, payment proof, item size)

Revision ID: c5a2d9e7f1b3
Revises: b4f1c2d3e5a6
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5a2d9e7f1b3"
down_revision: Union[str, Sequence[str], None] = "b4f1c2d3e5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(sa.Column("sizes", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("vk_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(
            sa.Column("vk_status", sa.String(length=20), nullable=False, server_default="off")
        )
        batch_op.add_column(sa.Column("vk_error", sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column("vk_image_url", sa.String(length=500), nullable=True))
        batch_op.create_index("ix_products_vk_id", ["vk_id"], unique=True)

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("vk_user_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("payment_proof", sa.String(length=300), nullable=True))
        batch_op.create_index("ix_orders_vk_user_id", ["vk_user_id"], unique=False)

    with op.batch_alter_table("order_items") as batch_op:
        batch_op.add_column(sa.Column("size", sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_column("size")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_index("ix_orders_vk_user_id")
        batch_op.drop_column("payment_proof")
        batch_op.drop_column("vk_user_id")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_index("ix_products_vk_id")
        batch_op.drop_column("vk_image_url")
        batch_op.drop_column("vk_error")
        batch_op.drop_column("vk_status")
        batch_op.drop_column("vk_id")
        batch_op.drop_column("sizes")
