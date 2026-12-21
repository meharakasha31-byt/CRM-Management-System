from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentPrincipal, DbSession, Principal, has_permission, require_csrf, require_permission
from app.core.security import password_hash, password_is_strong
from app.services.audit import record_audit
from app.models.identity import AuthSession, RefreshToken, Role, User
from app.models.organization import (
    Department,
    Designation,
    EmployeeProfile,
    Team,
    team_members,
)
from app.schemas.organization import (
    DepartmentCreate,
    DepartmentResponse,
    DesignationCreate,
    DesignationResponse,
    DirectoryEntry,
    EmployeeCreate,
    EmployeeResponse,
    OwnProfileResponse,
    ProfileUpdate,
    TeamCreate,
    TeamResponse,
)


router = APIRouter(prefix="/api/v1", tags=["organization"])


def _own_profile(user: User, profile: EmployeeProfile | None, db: Session) -> OwnProfileResponse:
    department = db.get(Department, profile.department_id) if profile and profile.department_id else None
    team = db.get(Team, profile.team_id) if profile and profile.team_id else None
    designation = db.get(Designation, profile.designation_id) if profile and profile.designation_id else None
    return OwnProfileResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        employee_code=profile.employee_code if profile else None,
        department=department.name if department else None,
        team=team.name if team else None,
        designation=designation.title if designation else None,
        phone=profile.phone if profile else None,
        address=profile.address if profile else None,
        profile_photo_url=profile.profile_photo_url if profile else None,
        theme_preference=user.theme_preference,
        joined_on=profile.joined_on if profile else None,
        employment_status=profile.employment_status if profile else None,
    )


@router.get("/organization/departments", response_model=list[DepartmentResponse])
def list_departments(
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[DepartmentResponse]:
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "settings.configure")
    else:
        allowed = has_permission(db, principal.user.id, principal.role.id, "employee.directory.view") or has_permission(
            db, principal.user.id, principal.role.id, "employee.view.team"
        )
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    return [DepartmentResponse.model_validate(row) for row in db.scalars(
        select(Department).where(Department.is_active.is_(True)).order_by(Department.name)
    ).all()]


@router.post(
    "/organization/departments",
    response_model=DepartmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_department(
    payload: DepartmentCreate,
    db: DbSession,
    _: Principal = Depends(require_permission("settings.configure")),
) -> DepartmentResponse:
    department = Department(name=payload.name.strip(), code=payload.code.upper())
    db.add(department)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Department name or code already exists") from None
    db.refresh(department)
    return DepartmentResponse.model_validate(department)


@router.post("/organization/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreate,
    db: DbSession,
    _: Principal = Depends(require_permission("settings.configure")),
) -> TeamResponse:
    if db.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    team = Team(name=payload.name.strip(), department_id=payload.department_id)
    db.add(team)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Team could not be created") from None
    db.refresh(team)
    return TeamResponse.model_validate(team)


@router.get("/organization/teams/me", response_model=list[TeamResponse])
def list_my_teams(principal: CurrentPrincipal, db: DbSession) -> list[TeamResponse]:
    teams = db.scalars(
        select(Team)
        .join(team_members, team_members.c.team_id == Team.id)
        .where(team_members.c.user_id == principal.user.id, Team.is_active.is_(True))
        .order_by(Team.name)
    ).all()
    return [TeamResponse.model_validate(team) for team in teams]


@router.get("/organization/teams", response_model=list[TeamResponse])
def list_teams(principal: CurrentPrincipal, db: DbSession) -> list[TeamResponse]:
    if principal.role.key not in {"admin", "ceo"}:
        raise HTTPException(status_code=403, detail="Permission denied")
    return [
        TeamResponse.model_validate(team)
        for team in db.scalars(
            select(Team).where(Team.is_active.is_(True)).order_by(Team.name)
        ).all()
    ]


@router.post(
    "/organization/designations",
    response_model=DesignationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_designation(
    payload: DesignationCreate,
    db: DbSession,
    _: Principal = Depends(require_permission("settings.configure")),
) -> DesignationResponse:
    designation = Designation(title=payload.title.strip())
    db.add(designation)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Designation already exists") from None
    db.refresh(designation)
    return DesignationResponse.model_validate(designation)


@router.get("/employees/directory", response_model=list[DirectoryEntry])
def employee_directory(
    db: DbSession,
    principal: CurrentPrincipal,
) -> list[DirectoryEntry]:
    query = (
        select(User, EmployeeProfile, Department, Designation)
        .outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
        .outerjoin(Department, Department.id == EmployeeProfile.department_id)
        .outerjoin(Designation, Designation.id == EmployeeProfile.designation_id)
        .where(User.is_active.is_(True))
    )
    if principal.role.key == "team_lead":
        if not has_permission(db, principal.user.id, principal.role.id, "employee.view.team"):
            raise HTTPException(status_code=403, detail="Permission denied")
        team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
        query = query.join(team_members, team_members.c.user_id == User.id).where(team_members.c.team_id.in_(team_ids))
    elif principal.role.key == "admin":
        if not has_permission(db, principal.user.id, principal.role.id, "employee.view.all"):
            raise HTTPException(status_code=403, detail="Permission denied")
    elif not has_permission(db, principal.user.id, principal.role.id, "employee.directory.view"):
        raise HTTPException(status_code=403, detail="Permission denied")
    rows = db.execute(query.order_by(User.display_name)).unique().all()
    return [
        DirectoryEntry(
            id=user.id,
            display_name=user.display_name,
            email=user.email,
            department=department.name if department else None,
            designation=designation.title if designation else None,
        )
        for user, profile, department, designation in rows
    ]


@router.get("/employees/me", response_model=OwnProfileResponse)
def get_my_profile(principal: CurrentPrincipal, db: DbSession) -> OwnProfileResponse:
    profile = db.get(EmployeeProfile, principal.user.id)
    return _own_profile(principal.user, profile, db)


@router.patch("/employees/me", response_model=OwnProfileResponse)
def update_my_profile(
    payload: ProfileUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
) -> OwnProfileResponse:
    changes = payload.model_dump(exclude_unset=True)
    profile_fields = {"phone", "address", "profile_photo_url"}
    profile = db.get(EmployeeProfile, principal.user.id)
    if profile is None and profile_fields.intersection(changes):
        raise HTTPException(status_code=404, detail="Employee profile not found")
    for field in profile_fields.intersection(changes):
        setattr(profile, field, changes[field])
    if "theme_preference" in changes and changes["theme_preference"] is not None:
        principal.user.theme_preference = changes["theme_preference"]
    db.commit()
    return _own_profile(principal.user, profile, db)


@router.get("/employees/team", response_model=list[EmployeeResponse])
def list_team_employees(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("employee.view.team")),
) -> list[EmployeeResponse]:
    if principal.role.key != "team_lead":
        raise HTTPException(status_code=403, detail="Permission denied")
    team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
    rows = db.execute(
        select(User, EmployeeProfile, Department, Team, Designation)
        .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
        .join(team_members, team_members.c.user_id == User.id)
        .outerjoin(Department, Department.id == EmployeeProfile.department_id)
        .outerjoin(Team, Team.id == EmployeeProfile.team_id)
        .outerjoin(Designation, Designation.id == EmployeeProfile.designation_id)
        .where(team_members.c.team_id.in_(team_ids), User.is_active.is_(True))
    ).all()
    return [
        EmployeeResponse(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=role.key,
            employee_code=profile.employee_code,
            department=department.name if department else None,
            team=team.name if team else None,
            designation=designation.title if designation else None,
            employment_status=profile.employment_status,
        )
        for user, profile, department, team, designation in rows
        for role in [user.roles[0]]
    ]


@router.get("/employees", response_model=list[EmployeeResponse])
def list_all_employees(
    db: DbSession,
    _: Principal = Depends(require_permission("employee.view.all")),
) -> list[EmployeeResponse]:
    rows = db.execute(
        select(User, Role, EmployeeProfile, Department, Team, Designation)
        .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
        .join(User.roles)
        .outerjoin(Department, Department.id == EmployeeProfile.department_id)
        .outerjoin(Team, Team.id == EmployeeProfile.team_id)
        .outerjoin(Designation, Designation.id == EmployeeProfile.designation_id)
        .where(User.is_active.is_(True))
        .order_by(User.display_name)
    ).all()
    return [
        EmployeeResponse(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=role.key,
            employee_code=profile.employee_code,
            department=department.name if department else None,
            team=team.name if team else None,
            designation=designation.title if designation else None,
            employment_status=profile.employment_status,
        )
        for user, role, profile, department, team, designation in rows
    ]


@router.post("/employees", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    db: DbSession,
    principal: CurrentPrincipal,
    _: Principal = Depends(require_permission("users.manage")),
    __: Principal = Depends(require_permission("employee.manage")),
) -> EmployeeResponse:
    if principal.role.key != "admin":
        raise HTTPException(status_code=403, detail="Permission denied")
    if not password_is_strong(payload.password):
        raise HTTPException(status_code=422, detail="Password does not meet the required strength")
    if db.scalar(select(User.id).where(User.email == str(payload.email).lower())):
        raise HTTPException(status_code=409, detail="Email already belongs to an account")
    role = db.scalar(select(Role).where(Role.key == payload.role_key))
    if role is None:
        raise HTTPException(status_code=422, detail="Unknown role")
    profile = EmployeeProfile(
        employee_code=payload.employee_code,
        department_id=payload.department_id,
        team_id=payload.team_id,
        shift_id=payload.shift_id,
        designation_id=payload.designation_id,
        manager_id=payload.manager_id,
        joined_on=payload.joined_on,
    )
    user = User(
        email=str(payload.email).lower(),
        display_name=payload.display_name.strip(),
        password_hash=password_hash.hash(payload.password),
        roles=[role],
    )
    db.add(user)
    try:
        db.flush()
        profile.user_id = user.id
        db.add(profile)
        if payload.team_id is not None:
            db.execute(team_members.insert().values(team_id=payload.team_id, user_id=user.id))
        record_audit(
            db,
            request,
            actor_id=principal.user.id,
            action="employee.created",
            resource_type="employee",
            resource_id=user.id,
            new_values={
                "role": role.key,
                "employee_code": profile.employee_code,
                "department_id": str(profile.department_id) if profile.department_id else None,
                "team_id": str(profile.team_id) if profile.team_id else None,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Employee code or organization assignment is invalid") from None
    db.refresh(user)
    db.refresh(profile)
    return EmployeeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=role.key,
        employee_code=profile.employee_code,
        department=db.get(Department, profile.department_id).name if profile.department_id else None,
        team=db.get(Team, profile.team_id).name if profile.team_id else None,
        designation=db.get(Designation, profile.designation_id).title if profile.designation_id else None,
        employment_status=profile.employment_status,
    )


@router.post("/employees/{employee_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_employee(
    employee_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("users.manage")),
    __: Principal = Depends(require_permission("employee.manage")),
    ___: None = Depends(require_csrf),
) -> None:
    if principal.role.key != "admin" or employee_id == principal.user.id:
        raise HTTPException(status_code=403, detail="Permission denied")
    employee = db.scalar(select(User).where(User.id == employee_id).with_for_update())
    if employee is None or not employee.is_active:
        raise HTTPException(status_code=404, detail="Active employee not found")
    now = datetime.now(timezone.utc)
    employee.is_active = False
    profile = db.get(EmployeeProfile, employee_id)
    if profile:
        profile.employment_status = "inactive"
    db.query(AuthSession).filter(
        AuthSession.user_id == employee_id,
        AuthSession.revoked_at.is_(None),
    ).update({AuthSession.revoked_at: now})
    db.query(RefreshToken).join(AuthSession).filter(
        AuthSession.user_id == employee_id,
        RefreshToken.revoked_at.is_(None),
    ).update({RefreshToken.revoked_at: now}, synchronize_session=False)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="employee.deactivated",
        resource_type="employee",
        resource_id=employee_id,
        old_values={"is_active": True},
        new_values={"is_active": False, "employment_status": "inactive"},
    )
    db.commit()