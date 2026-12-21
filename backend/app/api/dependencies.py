from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ACCESS_COOKIE, decode_signed_token
from app.db.database import SessionLocal
from app.models.identity import (
    AuthSession,
    Permission,
    Role,
    User,
    UserPermission,
    role_permissions,
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class Principal:
    user: User
    role: Role
    session: AuthSession


def get_principal(request: Request, db: DbSession) -> Principal:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    claims = decode_signed_token(token, "access")
    try:
        user_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
        role_id = UUID(claims["rid"])
    except (KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from None

    user = db.get(User, user_id)
    auth_session = db.get(AuthSession, session_id)
    role = db.get(Role, role_id)
    now = datetime.now(timezone.utc)
    if (
        user is None
        or not user.is_active
        or auth_session is None
        or auth_session.user_id != user_id
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= now
        or role is None
        or role not in user.roles
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    auth_session.last_seen_at = now
    return Principal(user=user, role=role, session=auth_session)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require_permission(permission_key: str) -> Callable:
    def permission_dependency(principal: CurrentPrincipal, db: DbSession) -> Principal:
        if not has_permission(db, principal.user.id, principal.role.id, permission_key):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
        return principal

    return permission_dependency


def has_permission(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    permission_key: str,
    scope: dict[str, Any] | None = None,
) -> bool:
    override = db.scalar(
        select(UserPermission).join(Permission).where(
            UserPermission.user_id == user_id,
            Permission.key == permission_key,
        )
    )
    if override is not None:
        if override.scope is None:
            return override.allowed
        override_scope = override.scope
        if scope is not None and override_scope == scope:
            return override.allowed
    return db.scalar(
        select(Permission.id)
        .join(role_permissions, role_permissions.c.permission_id == Permission.id)
        .where(
            role_permissions.c.role_id == role_id,
            Permission.key == permission_key,
        )
    ) is not None


def require_csrf(request: Request) -> None:
    cookie = request.cookies.get("deepvision_csrf")
    header = request.headers.get("X-CSRF-Token")
    if not cookie or not header or not secrets_compare(cookie, header):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")


def secrets_compare(first: str, second: str) -> bool:
    import hmac

    return hmac.compare_digest(first, second)