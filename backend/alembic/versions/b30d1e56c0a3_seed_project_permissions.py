"""Seed scoped project, task, and time-log permissions.

Revision ID: b30d1e56c0a3
Revises: a2cef4d6bb71
"""
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "b30d1e56c0a3"
down_revision: Union[str, None] = "a2cef4d6bb71"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PERMISSIONS = {
    "projects.view.team": "View projects assigned to the team",
    "projects.create.all": "Create projects company-wide",
    "projects.assign.team": "Assign project members within the team",
    "projects.assign.all": "Assign project members company-wide",
    "tasks.create.team": "Create tasks within the team",
    "tasks.create.all": "Create tasks company-wide",
    "tasks.assign.all": "Assign tasks company-wide",
    "tasks.manage.team": "Manage tasks within the team",
    "tasks.manage.all": "Manage tasks company-wide",
    "tasks.comment.assigned": "Comment on assigned tasks",
    "timelogs.view.self": "View own time logs",
    "timelogs.view.team": "View team time logs",
    "timelogs.view.all": "View company time logs",
    "timelogs.manage.self": "Record and edit own time logs",
    "timelogs.manage.team": "Review team time logs",
    "timelogs.manage.all": "Manage company time logs",
}

ROLE_GRANTS = {
    "employee": {
        "timelogs.view.self",
        "timelogs.manage.self",
        "tasks.comment.assigned",
    },
    "team_lead": {
        "projects.view.team",
        "projects.assign.team",
        "tasks.create.team",
        "tasks.assign.team",
        "tasks.manage.team",
        "timelogs.view.team",
        "timelogs.manage.team",
    },
    "admin": {
        "projects.create.all",
        "projects.assign.all",
        "tasks.create.all",
        "tasks.assign.all",
        "tasks.manage.all",
        "timelogs.view.all",
        "timelogs.manage.all",
    },
    "ceo": {"timelogs.view.all"},
}


def upgrade() -> None:
    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("description", sa.String()),
    )
    role_table = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
    )
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    permission_ids = dict(
        connection.execute(sa.select(permission_table.c.key, permission_table.c.id)).all()
    )
    missing = [key for key in PERMISSIONS if key not in permission_ids]
    if missing:
        rows = [
            {"id": uuid4(), "key": key, "description": PERMISSIONS[key]}
            for key in missing
        ]
        connection.execute(permission_table.insert(), rows)
        permission_ids.update({row["key"]: row["id"] for row in rows})

    role_ids = dict(connection.execute(sa.select(role_table.c.key, role_table.c.id)).all())
    existing = set(
        connection.execute(
            sa.select(role_permission_table.c.role_id, role_permission_table.c.permission_id)
        ).all()
    )
    grants = [
        {"role_id": role_ids[role_key], "permission_id": permission_ids[permission_key]}
        for role_key, keys in ROLE_GRANTS.items()
        for permission_key in keys
        if (role_ids[role_key], permission_ids[permission_key]) not in existing
    ]
    if grants:
        connection.execute(role_permission_table.insert(), grants)


def downgrade() -> None:
    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
    )
    role_table = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
    )
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    role_ids = dict(connection.execute(sa.select(role_table.c.key, role_table.c.id)).all())
    permission_ids = dict(
        connection.execute(
            sa.select(permission_table.c.key, permission_table.c.id).where(
                permission_table.c.key.in_(PERMISSIONS)
            )
        ).all()
    )
    for role_key, keys in ROLE_GRANTS.items():
        if role_key not in role_ids:
            continue
        ids = [permission_ids[key] for key in keys if key in permission_ids]
        if ids:
            connection.execute(
                role_permission_table.delete().where(
                    role_permission_table.c.role_id == role_ids[role_key],
                    role_permission_table.c.permission_id.in_(ids),
                )
            )
    if permission_ids:
        connection.execute(
            permission_table.delete().where(permission_table.c.id.in_(permission_ids.values()))
        )