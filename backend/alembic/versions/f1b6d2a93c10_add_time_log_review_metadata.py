"""Add reviewer metadata to time logs.

Revision ID: f1b6d2a93c10
Revises: 063697108462
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1b6d2a93c10"
down_revision: Union[str, None] = "063697108462"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("time_logs", sa.Column("reviewed_by_id", sa.Uuid(), nullable=True))
    op.add_column("time_logs", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("time_logs", sa.Column("review_reason", sa.String(length=500), nullable=True))
    op.create_foreign_key(
        "fk_time_logs_reviewed_by_id_users",
        "time_logs",
        "users",
        ["reviewed_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_time_logs_reviewed_by_id_users", "time_logs", type_="foreignkey")
    op.drop_column("time_logs", "review_reason")
    op.drop_column("time_logs", "reviewed_at")
    op.drop_column("time_logs", "reviewed_by_id")