
"""add brand active status

Revision ID: 4acdf70b15ff
Revises: e7775e898a99
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4acdf70b15ff"
down_revision: Union[str, None] = "e7775e898a99"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("brands", "is_active")
