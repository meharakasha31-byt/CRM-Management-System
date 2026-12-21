import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import CurrentPrincipal, DbSession, Principal, has_permission, require_csrf
from app.core.security import password_hash, password_is_strong
from app.models.identity import Role, User
from app.models.interns import Intern, InternCertificate, InternEvaluation, InternMentor
from app.models.organization import Department, Team, team_members
from app.schemas.interns import (
    InternAdminResponse,
    InternCreate,
    InternEvaluationCreate,
    InternEvaluationResponse,
    InternResponse,
    InternStatusUpdate,
    InternCertificateResponse,
)
from app.services.audit import record_audit


router = APIRouter(prefix="/api/v1/interns", tags=["interns"])


def _teams_for(user_id: UUID):
    return select(team_members.c.team_id).where(team_members.c.user_id == user_id)


def _can_view_intern(db, principal: Principal, intern: Intern) -> bool:
    if principal.role.key == "admin":
        return has_permission(db, principal.user.id, principal.role.id, "interns.view.all")
    if principal.role.key == "team_lead":
        return (
            intern.team_id is not None
            and has_permission(db, principal.user.id, principal.role.id, "interns.view.team")
            and db.scalar(
                select(team_members.c.user_id).where(
                    team_members.c.user_id == principal.user.id,
                    team_members.c.team_id == intern.team_id,
                )
            ) is not None
        )
    return intern.user_id == principal.user.id or intern.mentor_id == principal.user.id


def _intern_response(db, intern: Intern, include_stipend: bool):
    user = db.get(User, intern.user_id)
    values = {
        "id": intern.user_id,
        "intern_code": intern.intern_code,
        "display_name": user.display_name if user else "Deactivated account",
        "email": user.email if user else "deactivated@example.invalid",
        "department_id": intern.department_id,
        "team_id": intern.team_id,
        "mentor_id": intern.mentor_id,
        "start_date": intern.start_date,
        "end_date": intern.end_date,
        "status": intern.status,
        "certificate_status": intern.certificate_status,
    }
    if include_stipend:
        values["stipend"] = intern.stipend
        return InternAdminResponse(**values)
    return InternResponse(**values)


@router.get("", response_model=list[dict])
def list_interns(principal: CurrentPrincipal, db: DbSession) -> list[dict]:
    if principal.role.key == "admin" and has_permission(
        db, principal.user.id, principal.role.id, "interns.view.all"
    ):
        query = select(Intern)
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "interns.view.team"
    ):
        query = select(Intern).where(Intern.team_id.in_(_teams_for(principal.user.id)))
    else:
        query = select(Intern).where(
            (Intern.user_id == principal.user.id) | (Intern.mentor_id == principal.user.id)
        )
    rows = db.scalars(query.order_by(Intern.start_date.desc())).all()
    return [
        _intern_response(db, intern, principal.role.key == "admin").model_dump(mode="json")
        for intern in rows
    ]


@router.post("", response_model=InternResponse | InternAdminResponse, status_code=status.HTTP_201_CREATED)
def create_intern(
    payload: InternCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> InternResponse | InternAdminResponse:
    if payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="End date must be on or after the start date")
    if not password_is_strong(payload.password):
        raise HTTPException(status_code=422, detail="Password does not meet the required strength")
    if db.scalar(select(User.id).where(User.email == str(payload.email).lower())):
        raise HTTPException(status_code=409, detail="Email already belongs to an account")
    employee_role = db.scalar(select(Role).where(Role.key == "employee"))
    if employee_role is None:
        raise HTTPException(status_code=503, detail="Employee role is not configured")

    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "interns.manage.all")
    elif principal.role.key == "team_lead":
        allowed = has_permission(db, principal.user.id, principal.role.id, "interns.manage.team")
        if not payload.team_id or payload.team_id not in set(db.scalars(_teams_for(principal.user.id)).all()):
            allowed = False
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.department_id and db.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    if payload.team_id and db.get(Team, payload.team_id) is None:
        raise HTTPException(status_code=404, detail="Team not found")

    user = User(
        email=str(payload.email).lower(),
        display_name=payload.display_name.strip(),
        password_hash=password_hash.hash(payload.password),
        roles=[employee_role],
    )
    db.add(user)
    db.flush()
    intern = Intern(
        user_id=user.id,
        intern_code=payload.intern_code,
        department_id=payload.department_id,
        team_id=payload.team_id,
        mentor_id=payload.mentor_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        stipend=payload.stipend if principal.role.key == "admin" else None,
    )
    db.add(intern)
    if payload.team_id:
        db.execute(team_members.insert().values(team_id=payload.team_id, user_id=user.id))
    if payload.mentor_id:
        mentor = db.get(User, payload.mentor_id)
        if mentor is None or not mentor.is_active:
            raise HTTPException(status_code=404, detail="Active mentor not found")
        if principal.role.key == "team_lead" and payload.mentor_id != principal.user.id:
            mentor_is_team_member = db.scalar(
                select(team_members.c.user_id).where(
                    team_members.c.user_id == payload.mentor_id,
                    team_members.c.team_id.in_(_teams_for(principal.user.id)),
                )
            )
            if not mentor_is_team_member:
                raise HTTPException(status_code=403, detail="Mentor is outside your team")
        db.add(
            InternMentor(
                intern_id=user.id,
                mentor_id=payload.mentor_id,
                assigned_by_id=principal.user.id,
            )
        )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="intern.created",
        resource_type="intern",
        resource_id=user.id,
        new_values={"intern_code": intern.intern_code, "team_id": str(intern.team_id) if intern.team_id else None},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Intern code or account already exists") from None
    return _intern_response(db, intern, principal.role.key == "admin")


@router.get("/me", response_model=list[InternResponse])
def my_intern_profile(principal: CurrentPrincipal, db: DbSession) -> list[InternResponse]:
    rows = db.scalars(select(Intern).where(Intern.user_id == principal.user.id)).all()
    return [_intern_response(db, row, False) for row in rows]


@router.get("/{intern_id}", response_model=InternResponse | InternAdminResponse)
def get_intern(intern_id: UUID, principal: CurrentPrincipal, db: DbSession):
    intern = db.get(Intern, intern_id)
    if intern is None or not _can_view_intern(db, principal, intern):
        raise HTTPException(status_code=404, detail="Intern not found")
    return _intern_response(db, intern, principal.role.key == "admin")


@router.patch("/{intern_id}/status", response_model=InternResponse | InternAdminResponse)
def update_intern_status(
    intern_id: UUID,
    payload: InternStatusUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
):
    intern = db.scalar(select(Intern).where(Intern.user_id == intern_id).with_for_update())
    if intern is None:
        raise HTTPException(status_code=404, detail="Intern not found")
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "interns.manage.all")
    elif principal.role.key == "team_lead":
        allowed = (
            intern.team_id in set(db.scalars(_teams_for(principal.user.id)).all())
            and has_permission(db, principal.user.id, principal.role.id, "interns.manage.team")
        )
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    old_status = intern.status
    intern.status = payload.status
    if payload.status == "completed":
        intern.certificate_status = "eligible"
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="intern.status.updated",
        resource_type="intern",
        resource_id=intern_id,
        old_values={"status": old_status},
        new_values={"status": intern.status},
    )
    db.commit()
    return _intern_response(db, intern, principal.role.key == "admin")


@router.post("/{intern_id}/evaluations", response_model=InternEvaluationResponse, status_code=status.HTTP_201_CREATED)
def add_evaluation(
    intern_id: UUID,
    payload: InternEvaluationCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> InternEvaluationResponse:
    intern = db.get(Intern, intern_id)
    if intern is None:
        raise HTTPException(status_code=404, detail="Intern not found")
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "interns.manage.all")
    elif principal.role.key == "team_lead":
        allowed = _can_view_intern(db, principal, intern) and has_permission(
            db, principal.user.id, principal.role.id, "interns.manage.team"
        )
    else:
        allowed = intern.mentor_id == principal.user.id
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    evaluation = InternEvaluation(
        intern_id=intern_id,
        reviewer_id=principal.user.id,
        rating=payload.rating,
        feedback=payload.feedback.strip(),
    )
    db.add(evaluation)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="intern.evaluated",
        resource_type="intern",
        resource_id=intern_id,
        new_values={"rating": payload.rating},
    )
    db.commit()
    db.refresh(evaluation)
    return InternEvaluationResponse.model_validate(evaluation)


@router.get("/{intern_id}/evaluations", response_model=list[InternEvaluationResponse])
def list_evaluations(intern_id: UUID, principal: CurrentPrincipal, db: DbSession) -> list[InternEvaluationResponse]:
    intern = db.get(Intern, intern_id)
    if intern is None or not _can_view_intern(db, principal, intern):
        raise HTTPException(status_code=404, detail="Intern not found")
    rows = db.scalars(
        select(InternEvaluation).where(InternEvaluation.intern_id == intern_id).order_by(InternEvaluation.created_at.desc())
    ).all()
    return [InternEvaluationResponse.model_validate(row) for row in rows]


@router.post("/{intern_id}/certificate", response_model=InternCertificateResponse, status_code=status.HTTP_201_CREATED)
def issue_certificate(
    intern_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> InternCertificateResponse:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "interns.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    intern = db.scalar(select(Intern).where(Intern.user_id == intern_id).with_for_update())
    if intern is None or intern.status != "completed" or intern.certificate_status == "issued":
        raise HTTPException(status_code=409, detail="Intern is not eligible for certificate issuance")
    if db.scalar(select(InternEvaluation.id).where(InternEvaluation.intern_id == intern_id).limit(1)) is None:
        raise HTTPException(status_code=409, detail="An evaluation is required before certificate issuance")
    certificate = InternCertificate(
        intern_id=intern_id,
        certificate_code=f"DV-{secrets.token_urlsafe(12).upper()}",
        issued_by_id=principal.user.id,
    )
    intern.certificate_status = "issued"
    db.add(certificate)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="intern.certificate.issued",
        resource_type="intern",
        resource_id=intern_id,
        new_values={"certificate_status": "issued"},
    )
    db.commit()
    db.refresh(certificate)
    return InternCertificateResponse.model_validate(certificate)