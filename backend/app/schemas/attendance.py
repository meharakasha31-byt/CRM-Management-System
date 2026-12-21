from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import Annotated


class AttendanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    work_date: date
    check_in_at: datetime | None
    check_out_at: datetime | None
    status: str
    late_minutes: int


class AttendanceCorrectionCreate(BaseModel):
    attendance_id: UUID
    reason: str = Field(min_length=8, max_length=1000)
    requested_check_in_at: datetime | None = None
    requested_check_out_at: datetime | None = None


class AttendanceCorrectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    attendance_id: UUID
    reason: str
    requested_check_in_at: datetime | None
    requested_check_out_at: datetime | None
    status: str
    review_reason: str | None
    created_at: datetime


class AttendanceCorrectionDecision(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=500)


class ShiftCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    starts_at: time
    ends_at: time
    grace_minutes: int = Field(default=0, ge=0, le=180)


class ShiftUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    starts_at: time | None = None
    ends_at: time | None = None
    grace_minutes: int | None = Field(default=None, ge=0, le=180)
    is_active: bool | None = None


class HolidayCreate(BaseModel):
    holiday_date: date
    name: str = Field(min_length=2, max_length=160)
    department_id: UUID | None = None


class HolidayUpdate(BaseModel):
    holiday_date: date | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    department_id: UUID | None = None
    is_active: bool | None = None


class LeaveBalanceAllocation(BaseModel):
    user_id: UUID
    leave_type_id: UUID
    year: int = Field(ge=2000, le=2100)
    allocated_days: Annotated[Decimal, Field(ge=0, le=366, decimal_places=2)]


class LeaveTypeCreate(BaseModel):
    key: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    annual_allowance: Annotated[Decimal, Field(ge=0, le=366, decimal_places=2)]
    is_paid: bool = True


class LeaveTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    name: str
    annual_allowance: Decimal
    is_paid: bool


class LeaveRequestCreate(BaseModel):
    leave_type_id: UUID
    start_date: date
    end_date: date
    reason: str = Field(min_length=8, max_length=2000)


class LeaveRequestResponse(BaseModel):
    id: UUID
    user_id: UUID
    leave_type: str
    start_date: date
    end_date: date
    requested_days: Decimal
    status: str
    reason: str
    created_at: datetime


class LeaveBalanceResponse(BaseModel):
    leave_type: str
    year: int
    allocated_days: Decimal
    used_days: Decimal
    pending_days: Decimal
    available_days: Decimal


class LeaveDecision(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected)$")
    reason: str | None = Field(default=None, max_length=500)