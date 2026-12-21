from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.dependencies import CurrentPrincipal, DbSession, Principal, require_csrf, require_permission
from app.models.identity import Permission, Role, User, UserPermission
from app.schemas.access import PermissionResponse, RoleAssignment, RoleResponse, UserPermissionResponse, UserPermissionUpdate
from app.services.audit import record_audit


router = APIRouter(prefix="/api/v1/access", tags=["access control"])


def _require_admin(principal: Principal) -> None:
    if principal.role.key != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")


@router.get("/roles", response_model=list[RoleResponse])
def list_roles(
    db: DbSession,
    principal: Principal = Depends(require_permission("roles.manage")),
) -> list[RoleResponse]:
    _require_admin(principal)
    roles = db.scalars(
        select(Role).options(selectinload(Role.permissions)).where(Role.is_system.is_(True)).order_by(Role.key)
    ).all()
    return [
        RoleResponse(
            id=role.id,
            key=role.key,
            name=role.name,
            permissions=[PermissionResponse(key=item.key, description=item.description) for item in role.permissions],
        )
        for role in roles
    ]


@router.put("/users/{user_id}/role", response_model=RoleResponse)
def assign_user_role(
    user_id: UUID,
    payload: RoleAssignment,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("roles.manage")),
    __: None = Depends(require_csrf),
) -> RoleResponse:
    _require_admin(principal)
    if user_id == principal.user.id:
        raise HTTPException(status_code=403, detail="You cannot change your own role")
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    role = db.scalar(
        select(Role).options(selectinload(Role.permissions)).where(Role.key == payload.role_key)
    )
    if user is None or role is None:
        raise HTTPException(status_code=404, detail="User or system role not found")
    old_roles = sorted(item.key for item in user.roles)
    user.roles = [role]
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="user.role.updated",
        resource_type="user",
        resource_id=user.id,
        old_values={"roles": old_roles},
        new_values={"roles": [role.key]},
    )
    db.commit()
    return RoleResponse(
        id=role.id,
        key=role.key,
        name=role.name,
        permissions=[PermissionResponse(key=item.key, description=item.description) for item in role.permissions],
    )


@router.get("/users/{user_id}/permissions", response_model=list[UserPermissionResponse])
def list_user_permissions(
    user_id: UUID,
    db: DbSession,
    principal: Principal = Depends(require_permission("roles.manage")),
) -> list[UserPermissionResponse]:
    _require_admin(principal)
    if db.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    rows = db.scalars(select(UserPermission).where(UserPermission.user_id == user_id)).all()
    return [UserPermissionResponse.model_validate(row) for row in rows]


@router.put("/users/{user_id}/permissions", response_model=UserPermissionResponse)
def set_user_permission(
    user_id: UUID,
    payload: UserPermissionUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("roles.manage")),
    __: None = Depends(require_csrf),
) -> UserPermissionResponse:
    _require_admin(principal)
    if user_id == principal.user.id:
        raise HTTPException(status_code=403, detail="You cannot change your own permissions")
    user = db.get(User, user_id)
    permission = db.scalar(select(Permission).where(Permission.key == payload.permission_key))
    if user is None or permission is None:
        raise HTTPException(status_code=404, detail="User or permission not found")
    if payload.scope is not None:
        if set(payload.scope) != {"type", "id"} or payload.scope["type"] not in {"team", "project", "department"}:
            raise HTTPException(status_code=422, detail="Scope must identify a team, project, or department")
        try:
            UUID(str(payload.scope["id"]))
        except ValueError:
            raise HTTPException(status_code=422, detail="Scope id must be a UUID") from None

    override = db.scalar(
        select(UserPermission).where(
            UserPermission.user_id == user_id,
            UserPermission.permission_id == permission.id,
        ).with_for_update()
    )
    old_values = None
    if override is None:
        override = UserPermission(
            user_id=user_id,
            permission_id=permission.id,
            allowed=payload.allowed,
            scope=payload.scope,
            granted_by_id=principal.user.id,
        )
        db.add(override)
    else:
        old_values = {"allowed": override.allowed, "scope": override.scope}
        override.allowed = payload.allowed
        override.scope = payload.scope
        override.granted_by_id = principal.user.id
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="user.permission.updated",
        resource_type="user_permission",
        resource_id=override.id,
        old_values=old_values,
        new_values={"user_id": str(user_id), "permission": permission.key, "allowed": payload.allowed, "scope": payload.scope},
    )
    db.commit()
    db.refresh(override)
    return UserPermissionResponse.model_validate(override)