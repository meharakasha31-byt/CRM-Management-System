from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.dependencies import DbSession, Principal, require_permission
from app.models.audit import AuditLog
from app.schemas.audit import AuditLogResponse


router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: DbSession,
    limit: int = Query(default=100, ge=1, le=500),
    before_id: UUID | None = None,
    resource_type: str | None = Query(default=None, max_length=80),
    _: Principal = Depends(require_permission("audit.view")),
) -> list[AuditLogResponse]:
    query = select(AuditLog)
    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
    if before_id:
        cursor = db.get(AuditLog, before_id)
        if cursor:
            query = query.where(AuditLog.created_at < cursor.created_at)
    rows = db.scalars(query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)).all()
    return [AuditLogResponse.model_validate(row) for row in rows]