"""grant CEO project management permissions and cancelled status

Revision ID: b7e4c1a9d602
Revises: a4f8c2d1e903
Create Date: 2026-11-20 15:20:00.000000
"""
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "b7e4c1a9d602"
down_revision: Union[str, None] = "a4f8c2d1e903"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PERMISSIONS = {
    "projects.view.all": "View all company projects",
    "projects.create.all": "Create projects company-wide",
    "projects.manage.all": "Manage all company projects",
    "projects.assign.all": "Assign project members company-wide",
    "tasks.view.all": "View all company tasks",
    "tasks.create.all": "Create tasks company-wide",
    "tasks.assign.all": "Assign tasks company-wide",
    "tasks.manage.all": "Manage tasks company-wide",
}


def upgrade() -> None:
    op.drop_constraint("ck_projects_status", "projects", type_="check")
    op.create_check_constraint(
        "ck_projects_status",
        "projects",
        "status IN ('planned', 'active', 'on_hold', 'delayed', 'completed', 'cancelled', 'archived')",
    )
    connection = op.get_bind()
    permission_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("description", sa.String()),
    )
    role_table = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("key", sa.String()))
    role_permission_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    ids = dict(connection.execute(sa.select(permission_table.c.key, permission_table.c.id)).all())
    for key, description in PERMISSIONS.items():
        if key not in ids:
            permission_id = uuid4()
            connection.execute(permission_table.insert().values(id=permission_id, key=key, description=description))
            ids[key] = permission_id
    ceo_id = connection.execute(sa.select(role_table.c.id).where(role_table.c.key == "ceo")).scalar_one()
    existing = set(connection.execute(sa.select(role_permission_table.c.role_id, role_permission_table.c.permission_id)).all())
    for key in PERMISSIONS:
        pair = (ceo_id, ids[key])
        if pair not in existing:
            connection.execute(role_permission_table.insert().values(role_id=pair[0], permission_id=pair[1]))


def downgrade() -> None:
    op.drop_constraint("ck_projects_status", "projects", type_="check")
    op.create_check_constraint(
        "ck_projects_status",
        "projects",
        "status IN ('planned', 'active', 'on_hold', 'delayed', 'completed', 'archived')",
    )
