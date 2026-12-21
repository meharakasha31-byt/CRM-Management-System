from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PermissionResponse(BaseModel):
    key: str
    description: str


class RoleResponse(BaseModel):
    id: UUID
    key: str
    name: str
    permissions: list[PermissionResponse]


class RoleAssignment(BaseModel):
    role_key: str = Field(pattern=r"^(employee|team_lead|admin|ceo)$")


class UserPermissionUpdate(BaseModel):
    permission_key: str = Field(min_length=2, max_length=120)
    allowed: bool
    scope: dict[str, Any] | None = None


class UserPermissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    permission_id: UUID
    allowed: bool
    scope: dict[str, Any] | None