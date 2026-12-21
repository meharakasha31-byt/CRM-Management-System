from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentPrincipal, DbSession, Principal, has_permission, require_csrf
from app.models.collaboration import ApprovalRequest, ApprovalStep, Notification
from app.models.identity import Role, User, user_roles
from app.models.organization import Department, EmployeeProfile, Team, team_members
from app.models.projects import (
    Client,
    ClientContact,
    Project,
    ProjectMembership,
    ProjectMilestone,
    Task,
    TaskComment,
    TaskHistory,
    TimeLog,
)
from app.schemas.projects import (
    ClientCreate,
    ClientResponse,
    MilestoneCreate,
    MilestoneResponse,
    ProjectClosureRequest,
    ProjectCreate,
    ProjectMemberAdd,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectUpdate,
    TaskCommentCreate,
    TaskCommentResponse,
    TaskCreate,
    TaskHistoryResponse,
    TimeLogDecision,
    TimeLogReviewResponse,
    TaskResponse,
    TaskUpdate,
    TimeLogCreate,
    TimeLogResponse,
)
from app.schemas.collaboration import ApprovalResponse
from app.services.audit import record_audit


router = APIRouter(prefix="/api/v1", tags=["projects and tasks"])


def _teams_for(user_id: UUID):
    return select(team_members.c.team_id).where(team_members.c.user_id == user_id)


def _project_access(db: Session, principal: Principal, project: Project) -> bool:
    if principal.role.key == "admin":
        return has_permission(db, principal.user.id, principal.role.id, "projects.view.all")
    if principal.role.key == "ceo":
        return has_permission(db, principal.user.id, principal.role.id, "projects.view.all")
    if principal.role.key == "team_lead":
        if project.team_id and db.scalar(
            select(team_members.c.user_id).where(
                team_members.c.user_id == principal.user.id,
                team_members.c.team_id == project.team_id,
            )
        ):
            return has_permission(db, principal.user.id, principal.role.id, "projects.view.team")
    if has_permission(db, principal.user.id, principal.role.id, "projects.view.assigned"):
        return db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == principal.user.id,
            )
        ) is not None
    return False


def _require_project_access(db: Session, principal: Principal, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.archived_at is not None or not _project_access(db, principal, project):
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _task_access(db: Session, principal: Principal, task: Task) -> bool:
    if principal.role.key == "admin":
        return has_permission(db, principal.user.id, principal.role.id, "tasks.view.all")
    if principal.role.key == "ceo":
        return has_permission(db, principal.user.id, principal.role.id, "tasks.view.all")
    if principal.role.key == "team_lead":
        if task.project_id:
            project = db.get(Project, task.project_id)
            if project and project.team_id and db.scalar(
                select(team_members.c.user_id).where(
                    team_members.c.user_id == principal.user.id,
                    team_members.c.team_id == project.team_id,
                )
            ):
                return has_permission(db, principal.user.id, principal.role.id, "tasks.view.team")
    if task.assigned_to_id == principal.user.id:
        return has_permission(db, principal.user.id, principal.role.id, "tasks.view.assigned")
    if task.project_id and has_permission(db, principal.user.id, principal.role.id, "projects.view.assigned"):
        return db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == task.project_id,
                ProjectMembership.user_id == principal.user.id,
            )
        ) is not None
    return False


def _require_task_access(db: Session, principal: Principal, task_id: UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.archived_at is not None or not _task_access(db, principal, task):
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def _team_user(db: Session, lead_id: UUID, user_id: UUID) -> bool:
    return bool(
        db.scalar(
            select(team_members.c.user_id).where(
                team_members.c.user_id == user_id,
                team_members.c.team_id.in_(_teams_for(lead_id)),
            )
        )
    )


@router.get("/clients", response_model=list[ClientResponse])
def list_clients(
    db: DbSession,
    principal: CurrentPrincipal,
) -> list[ClientResponse]:
    if not has_permission(db, principal.user.id, principal.role.id, "clients.view"):
        raise HTTPException(status_code=403, detail="Permission denied")
    clients = db.scalars(
        select(Client).where(Client.archived_at.is_(None)).order_by(Client.company_name)
    ).all()
    return [ClientResponse.model_validate(client) for client in clients]


@router.post("/clients", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreate,
    request: Request,
    db: DbSession,
    principal: CurrentPrincipal,
    _: None = Depends(require_csrf),
) -> ClientResponse:
    if not has_permission(db, principal.user.id, principal.role.id, "clients.manage"):
        raise HTTPException(status_code=403, detail="Permission denied")
    client = Client(
        company_name=payload.company_name.strip(),
        business_details=payload.business_details,
        created_by_id=principal.user.id,
    )
    db.add(client)
    db.flush()
    if payload.contact_name:
        db.add(
            ClientContact(
                client_id=client.id,
                name=payload.contact_name.strip(),
                email=str(payload.contact_email) if payload.contact_email else None,
                phone=payload.contact_phone,
            )
        )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="client.created",
        resource_type="client",
        resource_id=client.id,
        new_values={"company_name": client.company_name, "status": client.status},
    )
    db.commit()
    db.refresh(client)
    return ClientResponse.model_validate(client)


@router.get("/projects", response_model=list[ProjectResponse])
def list_projects(principal: CurrentPrincipal, db: DbSession, include_archived: bool = Query(default=False)) -> list[ProjectResponse]:
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "projects.view.all"
    ):
        query = select(Project)
        if not include_archived:
            query = query.where(Project.archived_at.is_(None))
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "projects.view.team"
    ):
        query = select(Project).where(
            Project.archived_at.is_(None),
            Project.team_id.in_(_teams_for(principal.user.id)),
        )
    elif has_permission(db, principal.user.id, principal.role.id, "projects.view.assigned"):
        query = (
            select(Project)
            .join(ProjectMembership, ProjectMembership.project_id == Project.id)
            .where(
                ProjectMembership.user_id == principal.user.id,
                Project.archived_at.is_(None),
            )
        )
    else:
        raise HTTPException(status_code=403, detail="Permission denied")
    projects = db.scalars(query.order_by(Project.deadline, Project.name)).unique().all()
    return [ProjectResponse.model_validate(project) for project in projects]


@router.post("/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ProjectResponse:
    if payload.deadline and payload.start_date and payload.deadline < payload.start_date:
        raise HTTPException(status_code=422, detail="Deadline must be on or after the start date")
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "projects.create.all")
    elif principal.role.key == "ceo":
        allowed = has_permission(db, principal.user.id, principal.role.id, "projects.create.all")
    elif principal.role.key == "team_lead":
        allowed = has_permission(db, principal.user.id, principal.role.id, "projects.create.team")
        if not payload.team_id:
            allowed = False
        if payload.team_id and not db.scalar(
            select(team_members.c.user_id).where(
                team_members.c.user_id == principal.user.id,
                team_members.c.team_id == payload.team_id,
            )
        ):
            allowed = False
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.client_id and db.get(Client, payload.client_id) is None:
        raise HTTPException(status_code=404, detail="Client not found")
    if payload.team_id and db.get(Team, payload.team_id) is None:
        raise HTTPException(status_code=422, detail="Invalid team")
    if payload.department_id and db.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=422, detail="Invalid department")
    project = Project(
        name=payload.name.strip(),
        description=payload.description,
        client_id=payload.client_id,
        department_id=payload.department_id,
        team_id=payload.team_id,
        created_by_id=principal.user.id,
        start_date=payload.start_date,
        deadline=payload.deadline,
        priority=payload.priority,
    )
    db.add(project)
    db.flush()
    for member_id in set(payload.member_ids) | {principal.user.id}:
        member = db.get(User, member_id)
        if member is None or not member.is_active:
            raise HTTPException(status_code=422, detail="Project members must be active accounts")
        if principal.role.key == "team_lead" and not _team_user(db, principal.user.id, member_id):
            raise HTTPException(status_code=403, detail="A project member is outside your team")
        db.add(
            ProjectMembership(
                project_id=project.id,
                user_id=member_id,
                added_by_id=principal.user.id,
            )
        )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.created",
        resource_type="project",
        resource_id=project.id,
        new_values={
            "name": project.name,
            "status": project.status,
            "team_id": str(project.team_id) if project.team_id else None,
        },
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: UUID, principal: CurrentPrincipal, db: DbSession) -> ProjectResponse:
    project = _require_project_access(db, principal, project_id)
    return ProjectResponse.model_validate(project)


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ProjectResponse:
    project = _require_project_access(db, principal, project_id)
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "projects.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if "client_id" in payload.model_dump(exclude_unset=True) and payload.client_id is not None:
        if db.get(Client, payload.client_id) is None:
            raise HTTPException(status_code=404, detail="Client not found")
    if "department_id" in payload.model_dump(exclude_unset=True) and payload.department_id is not None:
        if db.get(Department, payload.department_id) is None:
            raise HTTPException(status_code=422, detail="Invalid department")
    if "team_id" in payload.model_dump(exclude_unset=True) and payload.team_id is not None:
        if db.get(Team, payload.team_id) is None:
            raise HTTPException(status_code=422, detail="Invalid team")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No changes supplied")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="Project name cannot be empty")
    start_date = changes.get("start_date", project.start_date)
    deadline = changes.get("deadline", project.deadline)
    if start_date and deadline and deadline < start_date:
        raise HTTPException(status_code=422, detail="Deadline must be on or after the start date")

    old_values: dict[str, str | None] = {}
    for field, value in changes.items():
        old_value = getattr(project, field)
        old_values[field] = str(old_value) if old_value is not None else None
        setattr(project, field, value)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.updated",
        resource_type="project",
        resource_id=project.id,
        old_values=old_values,
        new_values={key: str(value) if value is not None else None for key, value in changes.items()},
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.post("/projects/{project_id}/archive", response_model=ProjectResponse)
def archive_project(
    project_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ProjectResponse:
    project = _require_project_access(db, principal, project_id)
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "projects.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    old_status = project.status
    project.status = "archived"
    project.archived_at = datetime.now(timezone.utc)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.archived",
        resource_type="project",
        resource_id=project.id,
        old_values={"status": old_status, "archived_at": None},
        new_values={"status": project.status, "archived_at": project.archived_at.isoformat()},
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.post("/projects/{project_id}/restore", response_model=ProjectResponse)
def restore_project(
    project_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ProjectResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "projects.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if project.archived_at is None:
        raise HTTPException(status_code=409, detail="Project is not archived")
    project.archived_at = None
    project.status = "planned"
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.restored",
        resource_type="project",
        resource_id=project.id,
        old_values={"archived_at": "archived"},
        new_values={"archived_at": None, "status": "planned"},
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if principal.role.key not in {"admin", "ceo"} or not has_permission(
        db, principal.user.id, principal.role.id, "projects.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if db.scalar(select(Task.id).where(Task.project_id == project.id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="Projects with tasks must be archived instead of deleted")
    if db.scalar(select(ProjectMembership.id).where(ProjectMembership.project_id == project.id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="Projects with members must be archived instead of deleted")
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.deleted",
        resource_type="project",
        resource_id=project.id,
        old_values={"name": project.name, "status": project.status},
    )
    db.delete(project)
    db.commit()


@router.post(
    "/projects/{project_id}/closure-request",
    response_model=ApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_project_closure(
    project_id: UUID,
    payload: ProjectClosureRequest,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> ApprovalResponse:
    project = _require_project_access(db, principal, project_id)
    team_ids = set(db.scalars(_teams_for(principal.user.id)).all())
    if (
        principal.role.key != "team_lead"
        or project.team_id is None
        or project.team_id not in team_ids
        or not has_permission(db, principal.user.id, principal.role.id, "approvals.configure.team")
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    existing_request = db.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.request_type == "project_closure",
            ApprovalRequest.resource_type == "project",
            ApprovalRequest.resource_id == project.id,
            ApprovalRequest.status == "pending",
        )
    )
    if existing_request is not None:
        raise HTTPException(status_code=409, detail="A project closure request is already pending")
    admin_role = db.scalar(select(Role).where(Role.key == "admin"))
    admins = db.scalars(
        select(User)
        .join(user_roles, user_roles.c.user_id == User.id)
        .where(user_roles.c.role_id == admin_role.id, User.is_active.is_(True))
        .order_by(User.email)
    ).all() if admin_role is not None else []
    approver_candidates = sorted(admins, key=lambda admin: (admin.id != project.created_by_id, admin.email))
    approver = next(
        (
            admin for admin in approver_candidates
            if has_permission(db, admin.id, admin_role.id, "approvals.execute.assigned")
        ),
        None,
    ) if admin_role is not None else None
    if approver is None:
        raise HTTPException(status_code=409, detail="No eligible Admin approver is configured")

    approval = ApprovalRequest(
        request_type="project_closure",
        resource_type="project",
        resource_id=project.id,
        requested_by_id=principal.user.id,
        scope_type="team",
        scope_id=project.team_id,
        payload={"project_name": project.name, "reason": payload.reason.strip()},
    )
    db.add(approval)
    db.flush()
    db.add(ApprovalStep(approval_request_id=approval.id, step_order=1, approver_id=approver.id))
    db.add(
        Notification(
            recipient_id=approver.id,
            category="approval.pending",
            title="Project closure review",
            body=project.name,
            resource_type="approval",
            resource_id=approval.id,
        )
    )
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.closure.requested",
        resource_type="project",
        resource_id=project.id,
        new_values={"approval_id": str(approval.id), "reason": payload.reason.strip()},
    )
    db.commit()
    db.refresh(approval)
    return ApprovalResponse.model_validate(approval)


@router.post("/projects/{project_id}/members", status_code=status.HTTP_204_NO_CONTENT)
def add_project_member(
    project_id: UUID,
    payload: ProjectMemberAdd,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    project = _require_project_access(db, principal, project_id)
    permission_key = "projects.assign.all" if principal.role.key in {"admin", "ceo"} else "projects.assign.team"
    if principal.role.key not in {"admin", "ceo", "team_lead"} or not has_permission(
        db, principal.user.id, principal.role.id, permission_key
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    member = db.get(User, payload.user_id)
    if member is None or not member.is_active:
        raise HTTPException(status_code=404, detail="Active account not found")
    if principal.role.key == "team_lead" and (
        project.team_id is None or not _team_user(db, principal.user.id, member.id)
    ):
        raise HTTPException(status_code=403, detail="A project member is outside your team")
    if db.scalar(
        select(ProjectMembership.id).where(
            ProjectMembership.project_id == project.id,
            ProjectMembership.user_id == member.id,
        )
    ):
        raise HTTPException(status_code=409, detail="Account is already a project member")
    db.add(
        ProjectMembership(
            project_id=project.id,
            user_id=member.id,
            membership_role=payload.membership_role,
            added_by_id=principal.user.id,
        )
    )
    db.commit()


@router.delete("/projects/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_member(
    project_id: UUID,
    user_id: UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> None:
    project = _require_project_access(db, principal, project_id)
    permission_key = "projects.assign.all" if principal.role.key in {"admin", "ceo"} else "projects.assign.team"
    if principal.role.key not in {"admin", "ceo", "team_lead"} or not has_permission(
        db, principal.user.id, principal.role.id, permission_key
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if principal.role.key == "team_lead" and (
        project.team_id is None or not _team_user(db, principal.user.id, user_id)
    ):
        raise HTTPException(status_code=403, detail="A project member is outside your team")
    membership = db.scalar(
        select(ProjectMembership)
        .where(ProjectMembership.project_id == project.id, ProjectMembership.user_id == user_id)
        .with_for_update()
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    active_task_id = db.scalar(
        select(Task.id)
        .where(
            Task.project_id == project.id,
            Task.assigned_to_id == user_id,
            Task.status.not_in({"completed", "cancelled"}),
            Task.archived_at.is_(None),
        )
        .limit(1)
    )
    if active_task_id is not None:
        raise HTTPException(status_code=409, detail="Reassign active tasks before removing this project member")
    db.delete(membership)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="project.member.removed",
        resource_type="project",
        resource_id=project.id,
        old_values={"user_id": str(user_id), "membership_role": membership.membership_role},
        new_values={"removed": True},
    )
    db.commit()


@router.get("/projects/{project_id}/members", response_model=list[ProjectMemberResponse])
def list_project_members(
    project_id: UUID,
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[ProjectMemberResponse]:
    project = _require_project_access(db, principal, project_id)
    rows = db.execute(
        select(ProjectMembership, User.display_name)
        .join(User, User.id == ProjectMembership.user_id)
        .where(ProjectMembership.project_id == project.id, User.is_active.is_(True))
        .order_by(User.display_name)
    ).all()
    return [
        ProjectMemberResponse(
            user_id=membership.user_id,
            display_name=display_name,
            membership_role=membership.membership_role,
            created_at=membership.created_at,
        )
        for membership, display_name in rows
    ]


@router.post("/projects/{project_id}/milestones", response_model=MilestoneResponse, status_code=status.HTTP_201_CREATED)
def create_milestone(
    project_id: UUID,
    payload: MilestoneCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> MilestoneResponse:
    project = _require_project_access(db, principal, project_id)
    if principal.role.key not in {"admin", "team_lead"} or not has_permission(
        db,
        principal.user.id,
        principal.role.id,
        "projects.create.all" if principal.role.key == "admin" else "projects.create.team",
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if principal.role.key == "team_lead" and project.team_id not in set(db.scalars(_teams_for(principal.user.id)).all()):
        raise HTTPException(status_code=403, detail="Permission denied")
    milestone = ProjectMilestone(project_id=project.id, name=payload.name.strip(), due_date=payload.due_date)
    db.add(milestone)
    db.commit()
    db.refresh(milestone)
    return MilestoneResponse.model_validate(milestone)


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(principal: CurrentPrincipal, db: DbSession) -> list[TaskResponse]:
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "tasks.view.all"
    ):
        query = select(Task).where(Task.archived_at.is_(None))
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "tasks.view.team"
    ):
        query = select(Task).join(Project, Project.id == Task.project_id).where(
            Project.team_id.in_(_teams_for(principal.user.id)),
            Task.archived_at.is_(None),
        )
    elif has_permission(db, principal.user.id, principal.role.id, "tasks.view.assigned"):
        query = select(Task).where(
            Task.assigned_to_id == principal.user.id,
            Task.archived_at.is_(None),
        )
    else:
        raise HTTPException(status_code=403, detail="Permission denied")
    return [TaskResponse.model_validate(task) for task in db.scalars(query.order_by(Task.due_date, Task.title)).unique().all()]


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> TaskResponse:
    if payload.due_date and payload.start_date and payload.due_date < payload.start_date:
        raise HTTPException(status_code=422, detail="Due date must be on or after the start date")
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "tasks.create.all")
    elif principal.role.key == "ceo":
        allowed = has_permission(db, principal.user.id, principal.role.id, "tasks.create.all")
    elif principal.role.key == "team_lead":
        allowed = has_permission(db, principal.user.id, principal.role.id, "tasks.create.team")
    else:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    project = _require_project_access(db, principal, payload.project_id) if payload.project_id else None
    if principal.role.key == "team_lead" and (project is None or project.team_id not in set(db.scalars(_teams_for(principal.user.id)).all())):
        raise HTTPException(status_code=403, detail="Task must belong to your team's project")
    if payload.parent_task_id:
        parent_task = _require_task_access(db, principal, payload.parent_task_id)
        if parent_task.project_id != payload.project_id:
            raise HTTPException(status_code=422, detail="Subtasks must belong to the same project as their parent")
    if payload.assigned_to_id:
        assignee = db.get(User, payload.assigned_to_id)
        if assignee is None or not assignee.is_active:
            raise HTTPException(status_code=404, detail="Active assignee not found")
        if principal.role.key == "team_lead" and not _team_user(db, principal.user.id, assignee.id):
            raise HTTPException(status_code=403, detail="Assignee is outside your team")
        if project and not db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == assignee.id,
            )
        ):
            raise HTTPException(status_code=422, detail="Assignee must be a project member")
    task = Task(
        title=payload.title.strip(),
        description=payload.description,
        project_id=payload.project_id,
        parent_task_id=payload.parent_task_id,
        created_by_id=principal.user.id,
        assigned_to_id=payload.assigned_to_id,
        start_date=payload.start_date,
        due_date=payload.due_date,
        priority=payload.priority,
    )
    db.add(task)
    db.flush()
    db.add(TaskHistory(task_id=task.id, actor_id=principal.user.id, field_name="created", new_value="to_do"))
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="task.created",
        resource_type="task",
        resource_id=task.id,
        new_values={"status": task.status, "project_id": str(task.project_id) if task.project_id else None},
    )
    db.commit()
    db.refresh(task)
    return TaskResponse.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> TaskResponse:
    task = _require_task_access(db, principal, task_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No changes supplied")
    if principal.role.key == "employee":
        if task.assigned_to_id != principal.user.id or any(
            field not in {"status", "progress"} for field in changes
        ):
            raise HTTPException(status_code=403, detail="Employees may update status and progress on assigned tasks only")
        if not has_permission(db, principal.user.id, principal.role.id, "tasks.update.self"):
            raise HTTPException(status_code=403, detail="Permission denied")
    elif principal.role.key == "team_lead":
        if not has_permission(db, principal.user.id, principal.role.id, "tasks.manage.team"):
            raise HTTPException(status_code=403, detail="Permission denied")
        if task.project_id:
            project = db.get(Project, task.project_id)
            if project is None or project.team_id not in set(db.scalars(_teams_for(principal.user.id)).all()):
                raise HTTPException(status_code=403, detail="Task is outside your team")
    elif principal.role.key == "ceo":
        if not has_permission(db, principal.user.id, principal.role.id, "tasks.manage.all"):
            raise HTTPException(status_code=403, detail="Permission denied")
    elif principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "tasks.manage.all"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")

    audit_old_values: dict[str, str | None] = {}
    for field, value in changes.items():
        if field == "assigned_to_id" and value is not None:
            assignee = db.get(User, value)
            if assignee is None or not assignee.is_active:
                raise HTTPException(status_code=404, detail="Active assignee not found")
            if task.project_id and not db.scalar(
                select(ProjectMembership.id).where(
                    ProjectMembership.project_id == task.project_id,
                    ProjectMembership.user_id == value,
                )
            ):
                raise HTTPException(status_code=422, detail="Assignee must be a project member")
        old_value = getattr(task, field)
        audit_old_values[field] = str(old_value) if old_value is not None else None
        if old_value != value:
            db.add(
                TaskHistory(
                    task_id=task.id,
                    actor_id=principal.user.id,
                    field_name=field,
                    old_value=str(old_value) if old_value is not None else None,
                    new_value=str(value) if value is not None else None,
                )
            )
            setattr(task, field, value)
    if task.status == "completed":
        task.progress = 100
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="task.updated",
        resource_type="task",
        resource_id=task.id,
        old_values=audit_old_values,
        new_values={key: str(value) if value is not None else None for key, value in changes.items()},
    )
    db.commit()
    db.refresh(task)
    return TaskResponse.model_validate(task)


@router.get("/tasks/{task_id}/comments", response_model=list[TaskCommentResponse])
def list_task_comments(task_id: UUID, principal: CurrentPrincipal, db: DbSession) -> list[TaskCommentResponse]:
    task = _require_task_access(db, principal, task_id)
    rows = db.execute(
        select(TaskComment, User.display_name)
        .join(User, User.id == TaskComment.author_id)
        .where(TaskComment.task_id == task.id)
        .order_by(TaskComment.created_at)
    ).all()
    return [
        TaskCommentResponse(
            id=comment.id,
            task_id=comment.task_id,
            author_id=comment.author_id,
            author_name=name,
            body=comment.body,
            created_at=comment.created_at,
        )
        for comment, name in rows
    ]


@router.get("/tasks/{task_id}/history", response_model=list[TaskHistoryResponse])
def list_task_history(task_id: UUID, principal: CurrentPrincipal, db: DbSession) -> list[TaskHistoryResponse]:
    task = _require_task_access(db, principal, task_id)
    rows = db.execute(
        select(TaskHistory, User.display_name)
        .outerjoin(User, User.id == TaskHistory.actor_id)
        .where(TaskHistory.task_id == task.id)
        .order_by(TaskHistory.created_at)
    ).all()
    return [
        TaskHistoryResponse(
            id=entry.id,
            task_id=entry.task_id,
            actor_id=entry.actor_id,
            actor_name=actor_name,
            field_name=entry.field_name,
            old_value=entry.old_value,
            new_value=entry.new_value,
            created_at=entry.created_at,
        )
        for entry, actor_name in rows
    ]


@router.post("/tasks/{task_id}/comments", response_model=TaskCommentResponse, status_code=status.HTTP_201_CREATED)
def add_task_comment(
    task_id: UUID,
    payload: TaskCommentCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> TaskCommentResponse:
    task = _require_task_access(db, principal, task_id)
    if principal.role.key == "employee" and not has_permission(
        db, principal.user.id, principal.role.id, "tasks.comment.assigned"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    comment = TaskComment(task_id=task.id, author_id=principal.user.id, body=payload.body.strip())
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return TaskCommentResponse(
        id=comment.id,
        task_id=comment.task_id,
        author_id=comment.author_id,
        author_name=principal.user.display_name,
        body=comment.body,
        created_at=comment.created_at,
    )


@router.get("/time-logs/me", response_model=list[TimeLogResponse])
def my_time_logs(principal: CurrentPrincipal, db: DbSession) -> list[TimeLogResponse]:
    if not has_permission(db, principal.user.id, principal.role.id, "timelogs.view.self"):
        raise HTTPException(status_code=403, detail="Permission denied")
    logs = db.scalars(
        select(TimeLog).where(TimeLog.user_id == principal.user.id).order_by(TimeLog.started_at.desc()).limit(180)
    ).all()
    return [TimeLogResponse.model_validate(log) for log in logs]


@router.get("/time-logs/pending", response_model=list[TimeLogReviewResponse])
def pending_time_logs(principal: CurrentPrincipal, db: DbSession) -> list[TimeLogReviewResponse]:
    if principal.role.key == "admin" and all(
        has_permission(db, principal.user.id, principal.role.id, permission)
        for permission in ("timelogs.view.all", "timelogs.manage.all")
    ):
        query = select(TimeLog, User.display_name, Task.title).join(User, User.id == TimeLog.user_id).outerjoin(
            Task, Task.id == TimeLog.task_id
        ).where(TimeLog.approval_status == "pending")
    elif principal.role.key == "team_lead" and all(
        has_permission(db, principal.user.id, principal.role.id, permission)
        for permission in ("timelogs.view.team", "timelogs.manage.team")
    ):
        team_user_ids = select(team_members.c.user_id).where(team_members.c.team_id.in_(_teams_for(principal.user.id)))
        query = select(TimeLog, User.display_name, Task.title).join(User, User.id == TimeLog.user_id).outerjoin(
            Task, Task.id == TimeLog.task_id
        ).where(TimeLog.approval_status == "pending", TimeLog.user_id.in_(team_user_ids))
    else:
        raise HTTPException(status_code=403, detail="Permission denied")
    rows = db.execute(query.order_by(TimeLog.started_at.desc()).limit(180)).all()
    return [
        TimeLogReviewResponse(
            **TimeLogResponse.model_validate(log).model_dump(),
            user_name=user_name,
            task_title=task_title,
        )
        for log, user_name, task_title in rows
    ]


@router.post("/time-logs/{time_log_id}/decision", response_model=TimeLogResponse)
def decide_time_log(
    time_log_id: UUID,
    payload: TimeLogDecision,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> TimeLogResponse:
    if principal.role.key not in {"admin", "team_lead"}:
        raise HTTPException(status_code=403, detail="Permission denied")
    permission_key = "timelogs.manage.all" if principal.role.key == "admin" else "timelogs.manage.team"
    if not has_permission(db, principal.user.id, principal.role.id, permission_key):
        raise HTTPException(status_code=403, detail="Permission denied")
    log = db.scalar(select(TimeLog).where(TimeLog.id == time_log_id).with_for_update())
    if log is None or log.approval_status != "pending":
        raise HTTPException(status_code=404, detail="Pending time log not found")
    if log.user_id == principal.user.id:
        raise HTTPException(status_code=403, detail="You cannot review your own time log")
    if principal.role.key == "team_lead" and not _team_user(db, principal.user.id, log.user_id):
        raise HTTPException(status_code=403, detail="Time log is outside your team scope")
    if payload.decision == "rejected" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=422, detail="A reason is required when rejecting time")

    now = datetime.now(timezone.utc)
    log.approval_status = payload.decision
    log.approved_by_id = principal.user.id if payload.decision == "approved" else None
    log.reviewed_by_id = principal.user.id
    log.reviewed_at = now
    log.review_reason = payload.reason.strip() if payload.reason else None
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action=f"timelog.{payload.decision}",
        resource_type="time_log",
        resource_id=log.id,
        old_values={"approval_status": "pending"},
        new_values={"approval_status": log.approval_status, "reason": log.review_reason},
    )
    db.commit()
    db.refresh(log)
    return TimeLogResponse.model_validate(log)


@router.post("/time-logs", response_model=TimeLogResponse, status_code=status.HTTP_201_CREATED)
def create_time_log(
    payload: TimeLogCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> TimeLogResponse:
    if not has_permission(db, principal.user.id, principal.role.id, "timelogs.manage.self"):
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.started_at.tzinfo is None or payload.ended_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="Time log timestamps must include a timezone")
    if payload.ended_at <= payload.started_at or payload.ended_at > datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Time log interval is invalid")
    if payload.task_id:
        task = _require_task_access(db, principal, payload.task_id)
        if task.assigned_to_id != principal.user.id:
            raise HTTPException(status_code=403, detail="Time can only be logged to your assigned task")
    overlap = db.scalar(
        select(TimeLog.id).where(
            TimeLog.user_id == principal.user.id,
            TimeLog.started_at < payload.ended_at,
            TimeLog.ended_at > payload.started_at,
        )
    )
    if overlap:
        raise HTTPException(status_code=409, detail="Time log overlaps an existing record")
    log = TimeLog(
        task_id=payload.task_id,
        user_id=principal.user.id,
        started_at=payload.started_at,
        ended_at=payload.ended_at,
        description=payload.description,
        approval_status="pending" if principal.role.key == "employee" else "not_required",
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return TimeLogResponse.model_validate(log)