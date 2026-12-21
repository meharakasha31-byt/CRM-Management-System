"""grant role self service permissions

Revision ID: 1384bca65833
Revises: 6cc2a25f7d72
Create Date: 2026-11-15 10:12:01.516089
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '1384bca65833'
down_revision: Union[str, None] = '6cc2a25f7d72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ROLE_GRANTS = {
    'team_lead': {
        'attendance.view.self', 'attendance.mark.self', 'leaves.apply.self',
        'leaves.view.self', 'employee.profile.self', 'projects.view.assigned',
        'tasks.view.assigned', 'tasks.update.self', 'meetings.view.attending',
        'reports.view.self', 'timelogs.view.self', 'timelogs.manage.self',
    },
    'admin': {
        'attendance.view.self', 'attendance.mark.self', 'leaves.apply.self',
        'leaves.view.self', 'employee.profile.self', 'employee.directory.view',
        'reports.view.self', 'timelogs.view.self', 'timelogs.manage.self',
    },
    'ceo': {
        'attendance.view.self', 'attendance.mark.self', 'leaves.apply.self',
        'leaves.view.self', 'employee.profile.self', 'employee.directory.view',
        'meetings.view.attending', 'reports.view.self',
    },
}


def upgrade() -> None:
    connection = op.get_bind()
    roles = sa.table('roles', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    permissions = sa.table('permissions', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    role_permissions = sa.table(
        'role_permissions', sa.column('role_id', sa.Uuid()), sa.column('permission_id', sa.Uuid())
    )
    role_ids = dict(connection.execute(sa.select(roles.c.key, roles.c.id)).all())
    permission_ids = dict(connection.execute(sa.select(permissions.c.key, permissions.c.id)).all())
    existing = set(connection.execute(sa.select(role_permissions.c.role_id, role_permissions.c.permission_id)).all())
    grants = [
        {'role_id': role_ids[role_key], 'permission_id': permission_ids[key]}
        for role_key, keys in ROLE_GRANTS.items()
        for key in keys
        if (role_ids[role_key], permission_ids[key]) not in existing
    ]
    if grants:
        connection.execute(role_permissions.insert(), grants)


def downgrade() -> None:
    connection = op.get_bind()
    roles = sa.table('roles', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    permissions = sa.table('permissions', sa.column('id', sa.Uuid()), sa.column('key', sa.String()))
    role_permissions = sa.table(
        'role_permissions', sa.column('role_id', sa.Uuid()), sa.column('permission_id', sa.Uuid())
    )
    role_ids = dict(connection.execute(sa.select(roles.c.key, roles.c.id)).all())
    permission_ids = dict(connection.execute(sa.select(permissions.c.key, permissions.c.id)).all())
    for role_key, keys in ROLE_GRANTS.items():
        ids = [permission_ids[key] for key in keys]
        connection.execute(
            role_permissions.delete().where(
                role_permissions.c.role_id == role_ids[role_key],
                role_permissions.c.permission_id.in_(ids),
            )
        )