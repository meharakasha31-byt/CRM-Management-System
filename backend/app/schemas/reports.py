from datetime import date
from uuid import UUID

from pydantic import BaseModel


class DepartmentMetric(BaseModel):
    department_id: UUID | None
    department: str
    employee_count: int


class DailyAttendanceMetric(BaseModel):
    day: date
    present: int
    late: int
    absent: int


class ReportSummary(BaseModel):
    from_date: date
    to_date: date
    employee_count: int
    department_distribution: list[DepartmentMetric]
    attendance_days: int
    present_records: int
    late_records: int
    absent_records: int
    attendance_trend: list[DailyAttendanceMetric]
    leave_pending: int
    leave_approved: int
    active_projects: int
    delayed_projects: int
    open_tasks: int
    completed_tasks: int
    time_logged_minutes: int
    active_interns: int
    active_clients: int | None
    financial_data_configured: bool