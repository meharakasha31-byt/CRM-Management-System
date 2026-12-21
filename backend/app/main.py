from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import router as auth_router
from app.api.v1.attendance import router as attendance_router
from app.api.v1.audit import router as audit_router
from app.api.v1.access import router as access_router
from app.api.v1.interns import router as interns_router
from app.api.v1.collaboration import router as collaboration_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.organization import router as organization_router
from app.api.v1.projects import router as projects_router
from app.api.v1.reports import router as reports_router
from app.core.config import settings
from app.db.database import check_database


app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router)
app.include_router(attendance_router)
app.include_router(audit_router)
app.include_router(access_router)
app.include_router(interns_router)
app.include_router(collaboration_router)
app.include_router(dashboard_router)
app.include_router(organization_router)
app.include_router(projects_router)
app.include_router(reports_router)


@app.get("/api/v1/health")
def health_check() -> dict[str, str]:
    try:
        check_database()
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail={"status": "degraded", "database": "unavailable"},
        ) from None

    return {"status": "ok", "database": "connected"}