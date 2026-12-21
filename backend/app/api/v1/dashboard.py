from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.dependencies import CurrentPrincipal, DbSession, has_permission
from app.models.attendance import Attendance, LeaveBalance, LeaveRequest
from app.models.identity import User
from app.models.organization import EmployeeProfile, team_members
from app.models.projects import Project, ProjectMembership, Task
from app.schemas.dashboard import DashboardSummary


router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(principal: CurrentPrincipal, db: DbSession) -> DashboardSummary:
    today = datetime.now(timezone.utc).date()
    attendance = db.scalar(
        select(Attendance).where(
            Attendance.user_id == principal.user.id,
            Attendance.work_date == today,
        )
    )
    leave_available = db.scalar(
        select(func.coalesce(func.sum(LeaveBalance.allocated_days - LeaveBalance.used_days), 0)).where(
            LeaveBalance.user_id == principal.user.id,
            LeaveBalance.year == today.year,
        )
    )

    pending_leave_count: int | None = None
    employee_count: int | None = None
    present_count: int | None = None
    attendance_rate: float | None = None
    active_project_count: int | None = None
    open_task_count: int | None = None
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "projects.view.all"
    ):
        active_project_count = db.scalar(
            select(func.count(Project.id)).where(Project.archived_at.is_(None))
        ) or 0
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "projects.view.team"
    ):
        team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
        active_project_count = db.scalar(
            select(func.count(Project.id)).where(
                Project.team_id.in_(team_ids), Project.archived_at.is_(None)
            )
        ) or 0
    elif has_permission(db, principal.user.id, principal.role.id, "projects.view.assigned"):
        active_project_count = db.scalar(
            select(func.count(func.distinct(Project.id)))
            .join(ProjectMembership, ProjectMembership.project_id == Project.id)
            .where(
                ProjectMembership.user_id == principal.user.id,
                Project.archived_at.is_(None),
            )
        ) or 0

    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "tasks.view.all"
    ):
        open_task_count = db.scalar(
            select(func.count(Task.id)).where(
                Task.archived_at.is_(None),
                Task.status.not_in(["completed", "cancelled"]),
            )
        ) or 0
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "tasks.view.team"
    ):
        team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
        open_task_count = db.scalar(
            select(func.count(Task.id))
            .join(Project, Project.id == Task.project_id)
            .where(
                Project.team_id.in_(team_ids),
                Task.archived_at.is_(None),
                Task.status.not_in(["completed", "cancelled"]),
            )
        ) or 0
    elif has_permission(db, principal.user.id, principal.role.id, "tasks.view.assigned"):
        open_task_count = db.scalar(
            select(func.count(Task.id)).where(
                Task.assigned_to_id == principal.user.id,
                Task.archived_at.is_(None),
                Task.status.not_in(["completed", "cancelled"]),
            )
        ) or 0
    if principal.role.key == "admin" and has_permission(
        db, principal.user.id, principal.role.id, "leaves.approve.all"
    ):
        pending_leave_count = db.scalar(
            select(func.count(LeaveRequest.id)).where(LeaveRequest.status == "pending")
        ) or 0
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "leaves.approve.team"
    ):
        team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
        pending_leave_count = db.scalar(
            select(func.count(func.distinct(LeaveRequest.id)))
            .join(EmployeeProfile, EmployeeProfile.user_id == LeaveRequest.user_id)
            .join(team_members, team_members.c.user_id == EmployeeProfile.user_id)
            .where(LeaveRequest.status == "pending", team_members.c.team_id.in_(team_ids))
        ) or 0
        employee_count = db.scalar(
            select(func.count(func.distinct(User.id)))
            .join(team_members, team_members.c.user_id == User.id)
            .where(User.is_active.is_(True), team_members.c.team_id.in_(team_ids))
        ) or 0
        present_count = db.scalar(
            select(func.count(func.distinct(Attendance.user_id)))
            .join(team_members, team_members.c.user_id == Attendance.user_id)
            .where(
                Attendance.work_date == today,
                Attendance.status.in_(["present", "late"]),
                team_members.c.team_id.in_(team_ids),
            )
        ) or 0
    elif principal.role.key == "admin" or has_permission(
        db, principal.user.id, principal.role.id, "reports.view.company"
    ):
        employee_count = db.scalar(
            select(func.count(User.id))
            .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .where(User.is_active.is_(True), EmployeeProfile.employment_status != "inactive")
        ) or 0
        present_count = db.scalar(
            select(func.count(func.distinct(Attendance.user_id)))
            .join(User, User.id == Attendance.user_id)
            .join(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .where(
                Attendance.work_date == today,
                Attendance.status.in_(["present", "late"]),
                User.is_active.is_(True),
            )
        ) or 0
        if employee_count:
            attendance_rate = round(present_count / employee_count * 100, 1)
        if principal.role.key == "admin":
            pending_leave_count = db.scalar(
                select(func.count(LeaveRequest.id)).where(LeaveRequest.status == "pending")
            ) or 0
    if employee_count is not None and principal.role.key == "team_lead" and employee_count:
        attendance_rate = round((present_count or 0) / employee_count * 100, 1)

    return DashboardSummary(
        role=principal.role.key,
        work_date=today,
        attendance_status=attendance.status if attendance else None,
        leave_available_days=str(leave_available if leave_available is not None else Decimal("0")),
        pending_leave_requests=pending_leave_count,
        employee_count=employee_count,
        present_employee_count=present_count,
        attendance_rate=attendance_rate,
        active_project_count=active_project_count,
        open_task_count=open_task_count,
        data_configured={"projects": True, "tasks": True, "financials": False},
    )