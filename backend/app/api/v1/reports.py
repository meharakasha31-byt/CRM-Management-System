import csv
from datetime import date, datetime, timedelta, timezone
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.api.dependencies import CurrentPrincipal, DbSession, has_permission
from app.models.attendance import Attendance, LeaveRequest
from app.models.collaboration import ApprovalRequest
from app.models.identity import User
from app.models.interns import Intern
from app.models.organization import Department, EmployeeProfile, team_members
from app.models.projects import Client, Project, ProjectMembership, Task, TimeLog
from app.schemas.reports import DailyAttendanceMetric, DepartmentMetric, ReportSummary
from app.services.audit import record_audit


router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


def _scope(principal, db):
    if principal.role.key in {"admin", "ceo"} and has_permission(
        db, principal.user.id, principal.role.id, "reports.view.company"
    ):
        user_ids = select(EmployeeProfile.user_id).join(
            User, User.id == EmployeeProfile.user_id
        ).where(
            User.is_active.is_(True), EmployeeProfile.employment_status != "inactive"
        )
        return user_ids, None, "company"
    if principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "reports.view.team"
    ):
        team_ids = select(team_members.c.team_id).where(team_members.c.user_id == principal.user.id)
        user_ids = select(team_members.c.user_id).where(team_members.c.team_id.in_(team_ids))
        return user_ids, team_ids, "team"
    if has_permission(db, principal.user.id, principal.role.id, "reports.view.self"):
        return [principal.user.id], None, "self"
    raise HTTPException(status_code=403, detail="Permission denied")


@router.get("/summary", response_model=ReportSummary)
def report_summary(
    principal: CurrentPrincipal,
    db: DbSession,
    from_date: date = Query(default_factory=lambda: date.today() - timedelta(days=29)),
    to_date: date = Query(default_factory=date.today),
) -> ReportSummary:
    if to_date < from_date or (to_date - from_date).days > 365:
        raise HTTPException(status_code=422, detail="Date range must be between 1 and 366 days")
    scoped_user_ids, scoped_team_ids, scope_type = _scope(principal, db)
    employee_count = db.scalar(
        select(func.count(EmployeeProfile.user_id)).where(EmployeeProfile.user_id.in_(scoped_user_ids))
    ) or 0
    departments = db.execute(
        select(EmployeeProfile.department_id, Department.name, func.count(EmployeeProfile.user_id))
        .outerjoin(Department, Department.id == EmployeeProfile.department_id)
        .where(EmployeeProfile.user_id.in_(scoped_user_ids))
        .group_by(EmployeeProfile.department_id, Department.name)
        .order_by(Department.name)
    ).all()
    department_distribution = [
        DepartmentMetric(
            department_id=department_id,
            department=name or "Unassigned",
            employee_count=count,
        )
        for department_id, name, count in departments
    ]
    attendance_rows = db.execute(
        select(Attendance.work_date, Attendance.status, func.count(Attendance.id))
        .where(
            Attendance.user_id.in_(scoped_user_ids),
            Attendance.work_date.between(from_date, to_date),
        )
        .group_by(Attendance.work_date, Attendance.status)
        .order_by(Attendance.work_date)
    ).all()
    trend: dict[date, dict[str, int]] = {}
    for day, state, count in attendance_rows:
        trend.setdefault(day, {"present": 0, "late": 0, "absent": 0})
        if state in trend[day]:
            trend[day][state] = count
        elif state == "on_leave":
            continue
    attendance_trend = [
        DailyAttendanceMetric(day=day, **counts)
        for day, counts in sorted(trend.items())
    ]
    present_records = sum(item.present for item in attendance_trend)
    late_records = sum(item.late for item in attendance_trend)
    absent_records = sum(item.absent for item in attendance_trend)
    leave_query = select(LeaveRequest.status, func.count(LeaveRequest.id)).where(
        LeaveRequest.user_id.in_(scoped_user_ids),
        LeaveRequest.start_date <= to_date,
        LeaveRequest.end_date >= from_date,
    ).group_by(LeaveRequest.status)
    leave_counts = dict(db.execute(leave_query).all())

    project_query = select(Project.id).where(Project.archived_at.is_(None))
    task_query = select(Task.id).where(Task.archived_at.is_(None))
    if scope_type == "self":
        project_query = project_query.join(ProjectMembership).where(ProjectMembership.user_id == principal.user.id)
        task_query = task_query.where(Task.assigned_to_id == principal.user.id)
    elif scope_type == "team":
        project_query = project_query.where(Project.team_id.in_(scoped_team_ids))
        task_query = task_query.join(Project, Project.id == Task.project_id).where(Project.team_id.in_(scoped_team_ids))
    project_ids = project_query.subquery()
    task_ids = task_query.subquery()
    active_projects = db.scalar(select(func.count()).select_from(project_ids)) or 0
    delayed_projects = db.scalar(
        select(func.count(Project.id)).where(
            Project.id.in_(select(project_ids.c.id)),
            Project.status == "delayed",
        )
    ) or 0
    open_tasks = db.scalar(
        select(func.count(Task.id)).where(
            Task.id.in_(select(task_ids.c.id)),
            Task.status.not_in(["completed", "cancelled"]),
        )
    ) or 0
    completed_tasks = db.scalar(
        select(func.count(Task.id)).where(
            Task.id.in_(select(task_ids.c.id)), Task.status == "completed"
        )
    ) or 0
    log_query = select(func.coalesce(func.sum(func.extract("epoch", TimeLog.ended_at - TimeLog.started_at)), 0)).where(
        TimeLog.user_id.in_(scoped_user_ids),
        TimeLog.started_at >= datetime.combine(from_date, datetime.min.time(), timezone.utc),
        TimeLog.started_at < datetime.combine(to_date + timedelta(days=1), datetime.min.time(), timezone.utc),
        TimeLog.ended_at.is_not(None),
    )
    time_seconds = db.scalar(log_query) or 0
    active_interns = db.scalar(
        select(func.count(Intern.user_id)).where(
            Intern.user_id.in_(scoped_user_ids), Intern.status == "active"
        )
    ) or 0
    active_clients = None
    if has_permission(db, principal.user.id, principal.role.id, "clients.view") or scope_type == "company":
        active_clients = db.scalar(
            select(func.count(Client.id)).where(Client.status == "active", Client.archived_at.is_(None))
        ) or 0

    return ReportSummary(
        from_date=from_date,
        to_date=to_date,
        employee_count=employee_count,
        department_distribution=department_distribution,
        attendance_days=len(attendance_trend),
        present_records=present_records,
        late_records=late_records,
        absent_records=absent_records,
        attendance_trend=attendance_trend,
        leave_pending=leave_counts.get("pending", 0),
        leave_approved=leave_counts.get("approved", 0),
        active_projects=active_projects,
        delayed_projects=delayed_projects,
        open_tasks=open_tasks,
        completed_tasks=completed_tasks,
        time_logged_minutes=int(time_seconds // 60),
        active_interns=active_interns,
        active_clients=active_clients,
        financial_data_configured=False,
    )


@router.get("/attendance.csv")
def export_attendance_csv(
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    from_date: date,
    to_date: date,
):
    user_ids, _, scope_type = _scope(principal, db)
    permission = "reports.export.company" if scope_type == "company" else "reports.export.team"
    if scope_type == "self" or not has_permission(db, principal.user.id, principal.role.id, permission):
        raise HTTPException(status_code=403, detail="Permission denied")
    rows = db.execute(
        select(User.display_name, User.email, Attendance.work_date, Attendance.check_in_at,
               Attendance.check_out_at, Attendance.status, Attendance.late_minutes)
        .join(Attendance, Attendance.user_id == User.id)
        .where(
            Attendance.user_id.in_(user_ids),
            Attendance.work_date.between(from_date, to_date),
        )
        .order_by(Attendance.work_date, User.display_name)
    ).all()
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "email", "work_date", "check_in_at", "check_out_at", "status", "late_minutes"])
    writer.writerows(rows)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="report.attendance.exported",
        resource_type="attendance_report",
        resource_id=None,
        new_values={"from_date": from_date.isoformat(), "to_date": to_date.isoformat(), "row_count": len(rows)},
    )
    db.commit()
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=attendance-report.csv", "Cache-Control": "no-store"},
    )