from datetime import date

from pydantic import BaseModel


class DashboardSummary(BaseModel):
    role: str
    work_date: date
    attendance_status: str | None
    leave_available_days: str | None
    pending_leave_requests: int | None
    employee_count: int | None
    present_employee_count: int | None
    attendance_rate: float | None
    active_project_count: int | None = None
    open_task_count: int | None = None
    data_configured: dict[str, bool]