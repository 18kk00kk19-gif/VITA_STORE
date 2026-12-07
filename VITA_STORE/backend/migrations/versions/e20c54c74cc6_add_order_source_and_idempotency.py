
"""add order source and idempotency

Revision ID: e20c54c74cc6
Revises: 4acdf70b15ff
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e20c54c74cc6"
down_revision: Union[str, Sequence[str], None] = "4acdf70b15ff"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(
            sa.Column(
                "source",
                sa.String(length=30),
                nullable=False,
                server_default="web_admin",
            )
        )

        batch_op.add_column(
            sa.Column(
                "external_order_id",
                sa.String(length=100),
                nullable=True,
            )
        )

        batch_op.add_column(
            sa.Column(
                "idempotency_key",
                sa.String(length=100),
                nullable=True,
            )
        )

        batch_op.create_index(
            "ix_orders_source",
            ["source"],
            unique=False,
        )

        batch_op.create_unique_constraint(
            "uq_orders_source_external_id",
            ["source", "external_order_id"],
        )

        batch_op.create_unique_constraint(
            "uq_orders_source_idempotency",
            ["source", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint(
            "uq_orders_source_idempotency",
            type_="unique",
        )

        batch_op.drop_constraint(
            "uq_orders_source_external_id",
            type_="unique",
        )

        batch_op.drop_index("ix_orders_source")

        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("external_order_id")
        batch_op.drop_column("source")
