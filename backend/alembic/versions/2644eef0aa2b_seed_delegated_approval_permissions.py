"""seed delegated approval permissions

Revision ID: 2644eef0aa2b
Revises: b10dad3e6afc
Create Date: 2026-11-15 09:49:40.001261
"""
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = '2644eef0aa2b'
down_revision: Union[str, None] = 'b10dad3e6afc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ROLE_GRANTS = {
    'admin': {'approvals.execute.assigned'},
    'team_lead': {'approvals.configure.team', 'approvals.execute.assigned'},
}
PERMISSIONS = {
    'approvals.configure.team': 'Create approval requests within assigned teams',
    'approvals.execute.assigned': 'Decide approval steps explicitly assigned to this user',
}


def upgrade() -> None:
    connection = op.get_bind()
    permissions = sa.table(
        'permissions', sa.column('id', sa.Uuid()), sa.column('key', sa.String()),
        sa.column('description', sa.String()),
    )
    roles = sa.table('roles', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    role_permissions = sa.table(
        'role_permissions', sa.column('role_id', sa.Uuid()), sa.column('permission_id', sa.Uuid())
    )
    permission_ids = dict(connection.execute(sa.select(permissions.c.key, permissions.c.id)).all())
    for key, description in PERMISSIONS.items():
        if key not in permission_ids:
            permission_id = uuid4()
            connection.execute(permissions.insert().values(id=permission_id, key=key, description=description))
            permission_ids[key] = permission_id
    role_ids = dict(connection.execute(sa.select(roles.c.key, roles.c.id)).all())
    existing = set(connection.execute(sa.select(role_permissions.c.role_id, role_permissions.c.permission_id)).all())
    for role_key, keys in ROLE_GRANTS.items():
        for key in keys:
            pair = (role_ids[role_key], permission_ids[key])
            if pair not in existing:
                connection.execute(role_permissions.insert().values(role_id=pair[0], permission_id=pair[1]))


def downgrade() -> None:
    connection = op.get_bind()
    permissions = sa.table('permissions', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    roles = sa.table('roles', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    role_permissions = sa.table(
        'role_permissions', sa.column('role_id', sa.Uuid()), sa.column('permission_id', sa.Uuid())
    )
    role_ids = dict(connection.execute(sa.select(roles.c.key, roles.c.id)).all())
    permission_ids = dict(
        connection.execute(sa.select(permissions.c.key, permissions.c.id).where(permissions.c.key.in_(PERMISSIONS))).all()
    )
    for role_key, keys in ROLE_GRANTS.items():
        ids = [permission_ids[key] for key in keys if key in permission_ids]
        if ids:
            connection.execute(
                role_permissions.delete().where(
                    role_permissions.c.role_id == role_ids[role_key],
                    role_permissions.c.permission_id.in_(ids),
                )
            )
    if permission_ids:
        connection.execute(permissions.delete().where(permissions.c.id.in_(permission_ids.values())))