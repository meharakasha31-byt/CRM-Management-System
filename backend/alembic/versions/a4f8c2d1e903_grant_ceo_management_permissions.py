"""grant CEO meeting announcement and report permissions

Revision ID: a4f8c2d1e903
Revises: 9d7cba8ad1e2
Create Date: 2026-11-20 14:30:00.000000
"""
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "a4f8c2d1e903"
down_revision: Union[str, None] = "9d7cba8ad1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PERMISSIONS = {
    "meetings.manage.all": "Create, update, cancel, and delete company meetings",
    "announcements.publish": "Publish announcements across authorized company audiences",
    "reports.export.company": "Export company-wide reports",
}


def upgrade() -> None:
    connection = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("description", sa.String()),
    )
    roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("key", sa.String()))
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    permission_ids = dict(connection.execute(sa.select(permissions.c.key, permissions.c.id)).all())
    for key, description in PERMISSIONS.items():
        if key not in permission_ids:
            permission_id = uuid4()
            connection.execute(
                permissions.insert().values(id=permission_id, key=key, description=description)
            )
            permission_ids[key] = permission_id
    ceo_id = connection.execute(sa.select(roles.c.id).where(roles.c.key == "ceo")).scalar_one()
    existing = set(
        connection.execute(
            sa.select(role_permissions.c.role_id, role_permissions.c.permission_id)
        ).all()
    )
    for key in PERMISSIONS:
        pair = (ceo_id, permission_ids[key])
        if pair not in existing:
            connection.execute(
                role_permissions.insert().values(role_id=pair[0], permission_id=pair[1])
            )


def downgrade() -> None:
    connection = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
    )
    roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("key", sa.String()))
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    ceo_id = connection.execute(sa.select(roles.c.id).where(roles.c.key == "ceo")).scalar_one_or_none()
    permission_ids = dict(
        connection.execute(
            sa.select(permissions.c.key, permissions.c.id).where(
                permissions.c.key.in_(PERMISSIONS)
            )
        ).all()
    )
    if ceo_id:
        connection.execute(
            role_permissions.delete().where(
                role_permissions.c.role_id == ceo_id,
                role_permissions.c.permission_id.in_(permission_ids.values()),
            )
        )
