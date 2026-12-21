"""Add reversible holiday deactivation.

Revision ID: 9d7cba8ad1e2
Revises: f1b6d2a93c10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9d7cba8ad1e2"
down_revision: Union[str, None] = "f1b6d2a93c10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("holidays", sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False))


def downgrade() -> None:
    op.drop_column("holidays", "is_active")