from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import (
    CurrentPrincipal,
    DbSession,
    Principal,
    has_permission,
    require_csrf,
    require_permission,
)
from app.models.identity import AuthSession, RefreshToken, User
from app.models.attendance import (
    Attendance,
    AttendanceCorrection,
    LeaveApproval,
    Holiday,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    WorkingShift,
)
from app.models.organization import EmployeeProfile, team_members
from app.services.audit import record_audit
from app.schemas.attendance import (
    AttendanceCorrectionCreate,
    AttendanceCorrectionDecision,
    AttendanceCorrectionResponse,
    AttendanceResponse,
    HolidayCreate,
    HolidayUpdate,
    LeaveBalanceResponse,
    LeaveBalanceAllocation,
    LeaveDecision,
    LeaveRequestCreate,
    LeaveRequestResponse,
    LeaveTypeCreate,
    LeaveTypeResponse,
    ShiftCreate,
    ShiftUpdate,
)


router = APIRouter(prefix="/api/v1", tags=["attendance and leave"])


def _weekdays(start: date, end: date, holidays: set[date]) -> Decimal:
    count = sum(
        1
        for day_offset in range((end - start).days + 1)
        if (day := start + timedelta(days=day_offset)).weekday() < 5 and day not in holidays
    )
    return Decimal(count)


def _leave_request_response(request: LeaveRequest, leave_type: LeaveType) -> LeaveRequestResponse:
    return LeaveRequestResponse(
        id=request.id,
        user_id=request.user_id,
        leave_type=leave_type.name,
        start_date=request.start_date,
        end_date=request.end_date,
        requested_days=request.requested_days,
        status=request.status,
        reason=request.reason,
        created_at=request.created_at,
    )


def _team_scope_query(user_id: UUID):
    return select(team_members.c.team_id).where(team_members.c.user_id == user_id)


@router.get("/attendance/shifts")
def list_shifts(
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[dict[str, object]]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    shifts = db.scalars(select(WorkingShift).order_by(WorkingShift.name)).all()
    return [
        {
            "id": shift.id,
            "name": shift.name,
            "starts_at": shift.starts_at.isoformat(),
            "ends_at": shift.ends_at.isoformat(),
            "grace_minutes": shift.grace_minutes,
            "is_active": shift.is_active,
        }
        for shift in shifts
    ]


@router.post("/attendance/shifts", status_code=status.HTTP_201_CREATED)
def create_shift(
    payload: ShiftCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> dict[str, object]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.starts_at == payload.ends_at:
        raise HTTPException(status_code=422, detail="Shift start and end times must differ")
    shift = WorkingShift(
        name=payload.name.strip(),
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        grace_minutes=payload.grace_minutes,
    )
    db.add(shift)
    db.flush()
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="attendance.shift.created",
        resource_type="shift",
        resource_id=shift.id,
        new_values={"name": shift.name, "starts_at": shift.starts_at.isoformat(), "grace_minutes": shift.grace_minutes},
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Shift name already exists") from None
    db.refresh(shift)
    return {
        "id": shift.id,
        "name": shift.name,
        "starts_at": shift.starts_at.isoformat(),
        "ends_at": shift.ends_at.isoformat(),
        "grace_minutes": shift.grace_minutes,
        "is_active": shift.is_active,
    }


@router.patch("/attendance/shifts/{shift_id}")
def update_shift(
    shift_id: UUID,
    payload: ShiftUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> dict[str, object]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    shift = db.get(WorkingShift, shift_id)
    if shift is None:
        raise HTTPException(status_code=404, detail="Shift not found")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No changes supplied")
    if any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Shift fields cannot be null")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="Shift name cannot be empty")
    starts_at = changes.get("starts_at", shift.starts_at)
    ends_at = changes.get("ends_at", shift.ends_at)
    if starts_at == ends_at:
        raise HTTPException(status_code=422, detail="Shift start and end times must differ")
    old_values = {key: getattr(shift, key).isoformat() if hasattr(getattr(shift, key), "isoformat") else getattr(shift, key) for key in changes}
    for key, value in changes.items():
        setattr(shift, key, value)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="attendance.shift.updated",
        resource_type="shift",
        resource_id=shift.id,
        old_values=old_values,
        new_values={key: value.isoformat() if hasattr(value, "isoformat") else value for key, value in changes.items()},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Shift name already exists") from None
    db.refresh(shift)
    return {
        "id": shift.id,
        "name": shift.name,
        "starts_at": shift.starts_at.isoformat(),
        "ends_at": shift.ends_at.isoformat(),
        "grace_minutes": shift.grace_minutes,
        "is_active": shift.is_active,
    }


@router.get("/attendance/holidays")
def list_holidays(
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[dict[str, object]]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    holidays = db.scalars(select(Holiday).order_by(Holiday.holiday_date)).all()
    return [
        {"id": holiday.id, "holiday_date": holiday.holiday_date, "name": holiday.name, "department_id": holiday.department_id, "is_active": holiday.is_active}
        for holiday in holidays
    ]


@router.post("/attendance/holidays", status_code=status.HTTP_201_CREATED)
def create_holiday(
    payload: HolidayCreate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> dict[str, object]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.department_id and db.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    holiday = Holiday(
        holiday_date=payload.holiday_date,
        name=payload.name.strip(),
        department_id=payload.department_id,
    )
    db.add(holiday)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Holiday already exists for that date") from None
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="attendance.holiday.created",
        resource_type="holiday",
        resource_id=holiday.id,
        new_values={"holiday_date": holiday.holiday_date.isoformat(), "department_id": str(holiday.department_id) if holiday.department_id else None},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Holiday already exists for that date") from None
    return {"id": holiday.id, "holiday_date": holiday.holiday_date, "name": holiday.name, "department_id": holiday.department_id, "is_active": holiday.is_active}


@router.patch("/attendance/holidays/{holiday_id}")
def update_holiday(
    holiday_id: UUID,
    payload: HolidayUpdate,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> dict[str, object]:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    holiday = db.get(Holiday, holiday_id)
    if holiday is None:
        raise HTTPException(status_code=404, detail="Holiday not found")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No changes supplied")
    if any(value is None for key, value in changes.items() if key != "department_id"):
        raise HTTPException(status_code=422, detail="Holiday fields cannot be null")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="Holiday name cannot be empty")
    if changes.get("department_id") and db.get(Department, changes["department_id"]) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    old_values = {
        key: getattr(holiday, key).isoformat() if hasattr(getattr(holiday, key), "isoformat") else (
            str(getattr(holiday, key)) if getattr(holiday, key) is not None else None
        )
        for key in changes
    }
    for key, value in changes.items():
        setattr(holiday, key, value)
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="attendance.holiday.updated",
        resource_type="holiday",
        resource_id=holiday.id,
        old_values=old_values,
        new_values={key: value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else None) for key, value in changes.items()},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Holiday already exists for that date") from None
    db.refresh(holiday)
    return {
        "id": holiday.id,
        "holiday_date": holiday.holiday_date,
        "name": holiday.name,
        "department_id": holiday.department_id,
        "is_active": holiday.is_active,
    }


@router.put("/leave/balances", response_model=LeaveBalanceResponse)
def allocate_leave_balance(
    payload: LeaveBalanceAllocation,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> LeaveBalanceResponse:
    if principal.role.key != "admin" or not has_permission(
        db, principal.user.id, principal.role.id, "settings.configure"
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    target_user = db.get(User, payload.user_id)
    leave_type = db.get(LeaveType, payload.leave_type_id)
    if target_user is None or leave_type is None:
        raise HTTPException(status_code=404, detail="User or leave type not found")
    balance = db.scalar(
        select(LeaveBalance).where(
            LeaveBalance.user_id == payload.user_id,
            LeaveBalance.leave_type_id == payload.leave_type_id,
            LeaveBalance.year == payload.year,
        ).with_for_update()
    )
    old_allocated = balance.allocated_days if balance else None
    if balance is None:
        balance = LeaveBalance(
            user_id=payload.user_id,
            leave_type_id=payload.leave_type_id,
            year=payload.year,
            allocated_days=payload.allocated_days,
        )
        db.add(balance)
    else:
        balance.allocated_days = payload.allocated_days
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action="leave.balance.allocated",
        resource_type="leave_balance",
        resource_id=balance.id,
        old_values={"allocated_days": str(old_allocated)} if old_allocated is not None else None,
        new_values={"allocated_days": str(payload.allocated_days), "year": payload.year},
    )
    db.commit()
    pending = db.scalar(
        select(func.coalesce(func.sum(LeaveRequest.requested_days), 0)).where(
            LeaveRequest.user_id == payload.user_id,
            LeaveRequest.leave_type_id == payload.leave_type_id,
            LeaveRequest.status == "pending",
            LeaveRequest.start_date >= date(payload.year, 1, 1),
            LeaveRequest.end_date <= date(payload.year, 12, 31),
        )
    ) or Decimal("0")
    return LeaveBalanceResponse(
        leave_type=leave_type.name,
        year=payload.year,
        allocated_days=balance.allocated_days,
        used_days=balance.used_days,
        pending_days=pending,
        available_days=max(Decimal("0"), balance.allocated_days - balance.used_days - pending),
    )


def _user_in_lead_team(db: Session, lead_id: UUID, employee_id: UUID) -> bool:
    lead_team_ids = _team_scope_query(lead_id)
    return bool(
        db.scalar(
            select(func.count())
            .select_from(team_members)
            .where(
                team_members.c.user_id == employee_id,
                team_members.c.team_id.in_(lead_team_ids),
            )
        )
    )


@router.get("/attendance/me", response_model=list[AttendanceResponse])
def my_attendance(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.view.self")),
) -> list[AttendanceResponse]:
    rows = db.scalars(
        select(Attendance)
        .where(Attendance.user_id == principal.user.id)
        .order_by(Attendance.work_date.desc())
        .limit(180)
    ).all()
    return [AttendanceResponse.model_validate(row) for row in rows]


@router.post("/attendance/check-in", response_model=AttendanceResponse, status_code=status.HTTP_201_CREATED)
def check_in(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.mark.self")),
    __: None = Depends(require_csrf),
) -> AttendanceResponse:
    today = datetime.now(timezone.utc).date()
    db.scalar(select(User.id).where(User.id == principal.user.id).with_for_update())
    existing = db.scalar(
        select(Attendance).where(
            Attendance.user_id == principal.user.id,
            Attendance.work_date == today,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="Attendance is already recorded for today")
    now = datetime.now(timezone.utc)
    employee_profile = db.get(EmployeeProfile, principal.user.id)
    shift = db.get(WorkingShift, employee_profile.shift_id) if employee_profile and employee_profile.shift_id else None
    late_minutes = 0
    attendance_status = "present"
    if shift and shift.is_active:
        shift_start = datetime.combine(today, shift.starts_at, tzinfo=timezone.utc)
        late_minutes = max(0, int((now - shift_start - timedelta(minutes=shift.grace_minutes)).total_seconds() // 60))
        if late_minutes > 0:
            attendance_status = "late"
    attendance = Attendance(
        user_id=principal.user.id,
        work_date=today,
        check_in_at=now,
        status=attendance_status,
        late_minutes=late_minutes,
    )
    db.add(attendance)
    db.commit()
    db.refresh(attendance)
    return AttendanceResponse.model_validate(attendance)


@router.post("/attendance/check-out", response_model=AttendanceResponse)
def check_out(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.mark.self")),
    __: None = Depends(require_csrf),
) -> AttendanceResponse:
    today = datetime.now(timezone.utc).date()
    attendance = db.scalar(
        select(Attendance)
        .where(Attendance.user_id == principal.user.id, Attendance.work_date == today)
        .with_for_update()
    )
    if attendance is None or attendance.check_in_at is None:
        raise HTTPException(status_code=409, detail="Check in before checking out")
    if attendance.check_out_at is not None:
        raise HTTPException(status_code=409, detail="Attendance is already checked out")
    attendance.check_out_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(attendance)
    return AttendanceResponse.model_validate(attendance)


@router.post(
    "/attendance/corrections",
    response_model=AttendanceCorrectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_attendance_correction(
    payload: AttendanceCorrectionCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.view.self")),
    __: None = Depends(require_csrf),
) -> AttendanceCorrectionResponse:
    attendance = db.get(Attendance, payload.attendance_id)
    if attendance is None or attendance.user_id != principal.user.id:
        raise HTTPException(status_code=404, detail="Attendance record not found")
    if payload.requested_check_in_at is None and payload.requested_check_out_at is None:
        raise HTTPException(status_code=422, detail="At least one corrected time is required")
    pending = db.scalar(
        select(AttendanceCorrection.id).where(
            AttendanceCorrection.attendance_id == attendance.id,
            AttendanceCorrection.status == "pending",
        )
    )
    if pending:
        raise HTTPException(status_code=409, detail="A correction request is already pending")
    correction = AttendanceCorrection(
        user_id=principal.user.id,
        attendance_id=attendance.id,
        reason=payload.reason,
        requested_check_in_at=payload.requested_check_in_at,
        requested_check_out_at=payload.requested_check_out_at,
    )
    db.add(correction)
    db.commit()
    db.refresh(correction)
    return AttendanceCorrectionResponse.model_validate(correction)


@router.get("/attendance/corrections/pending", response_model=list[AttendanceCorrectionResponse])
def pending_attendance_corrections(
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.correct.all")),
) -> list[AttendanceCorrectionResponse]:
    rows = db.scalars(
        select(AttendanceCorrection)
        .where(AttendanceCorrection.status == "pending")
        .order_by(AttendanceCorrection.created_at)
    ).all()
    return [AttendanceCorrectionResponse.model_validate(row) for row in rows]


@router.post(
    "/attendance/corrections/{correction_id}/decision",
    response_model=AttendanceCorrectionResponse,
)
def decide_attendance_correction(
    correction_id: UUID,
    payload: AttendanceCorrectionDecision,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("attendance.correct.all")),
    __: None = Depends(require_csrf),
) -> AttendanceCorrectionResponse:
    if principal.role.key != "admin":
        raise HTTPException(status_code=403, detail="Permission denied")
    if payload.decision == "rejected" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=422, detail="A reason is required when rejecting a correction")
    correction = db.scalar(
        select(AttendanceCorrection)
        .where(AttendanceCorrection.id == correction_id)
        .with_for_update()
    )
    if correction is None or correction.status != "pending":
        raise HTTPException(status_code=404, detail="Pending correction not found")
    attendance = db.scalar(
        select(Attendance).where(Attendance.id == correction.attendance_id).with_for_update()
    )
    if attendance is None:
        raise HTTPException(status_code=404, detail="Attendance record not found")
    correction.status = payload.decision
    correction.reviewed_by_id = principal.user.id
    correction.review_reason = payload.reason.strip() if payload.reason else None
    correction.reviewed_at = datetime.now(timezone.utc)
    if payload.decision == "approved":
        check_in_at = correction.requested_check_in_at or attendance.check_in_at
        check_out_at = correction.requested_check_out_at or attendance.check_out_at
        if check_in_at and check_out_at and check_out_at < check_in_at:
            raise HTTPException(status_code=409, detail="Corrected check-out cannot precede check-in")
        attendance.check_in_at = check_in_at
        attendance.check_out_at = check_out_at
    record_audit(
        db,
        request,
        actor_id=principal.user.id,
        action=f"attendance.correction.{payload.decision}",
        resource_type="attendance_correction",
        resource_id=correction.id,
        old_values={"status": "pending"},
        new_values={"status": payload.decision, "review_reason": correction.review_reason},
    )
    db.commit()
    db.refresh(correction)
    return AttendanceCorrectionResponse.model_validate(correction)


@router.get("/leave/types", response_model=list[LeaveTypeResponse])
def available_leave_types(
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[LeaveTypeResponse]:
    if principal.role.key == "admin":
        allowed = has_permission(db, principal.user.id, principal.role.id, "settings.configure")
    else:
        allowed = has_permission(db, principal.user.id, principal.role.id, "leaves.apply.self")
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission denied")
    rows = db.scalars(select(LeaveType).where(LeaveType.is_active.is_(True)).order_by(LeaveType.name)).all()
    return [LeaveTypeResponse.model_validate(row) for row in rows]


@router.post("/leave/types", response_model=LeaveTypeResponse, status_code=status.HTTP_201_CREATED)
def create_leave_type(
    payload: LeaveTypeCreate,
    db: DbSession,
    _: Principal = Depends(require_permission("settings.configure")),
    __: None = Depends(require_csrf),
) -> LeaveTypeResponse:
    leave_type = LeaveType(
        key=payload.key,
        name=payload.name.strip(),
        annual_allowance=payload.annual_allowance,
        is_paid=payload.is_paid,
    )
    db.add(leave_type)
    db.commit()
    db.refresh(leave_type)
    return LeaveTypeResponse.model_validate(leave_type)


@router.get("/leave/me/balances", response_model=list[LeaveBalanceResponse])
def my_leave_balances(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("leaves.view.self")),
) -> list[LeaveBalanceResponse]:
    year = datetime.now(timezone.utc).year
    leave_types = db.scalars(select(LeaveType).where(LeaveType.is_active.is_(True))).all()
    result: list[LeaveBalanceResponse] = []
    for leave_type in leave_types:
        balance = db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.user_id == principal.user.id,
                LeaveBalance.leave_type_id == leave_type.id,
                LeaveBalance.year == year,
            )
        )
        allocated = balance.allocated_days if balance else leave_type.annual_allowance
        used = balance.used_days if balance else Decimal("0")
        pending = db.scalar(
            select(func.coalesce(func.sum(LeaveRequest.requested_days), 0)).where(
                LeaveRequest.user_id == principal.user.id,
                LeaveRequest.leave_type_id == leave_type.id,
                LeaveRequest.status == "pending",
                LeaveRequest.start_date >= date(year, 1, 1),
                LeaveRequest.end_date <= date(year, 12, 31),
            )
        ) or Decimal("0")
        result.append(
            LeaveBalanceResponse(
                leave_type=leave_type.name,
                year=year,
                allocated_days=allocated,
                used_days=used,
                pending_days=pending,
                available_days=max(Decimal("0"), allocated - used - pending),
            )
        )
    return result


@router.get("/leave/me/requests", response_model=list[LeaveRequestResponse])
def my_leave_requests(
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("leaves.view.self")),
) -> list[LeaveRequestResponse]:
    rows = db.execute(
        select(LeaveRequest, LeaveType)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .where(LeaveRequest.user_id == principal.user.id)
        .order_by(LeaveRequest.created_at.desc())
    ).all()
    return [_leave_request_response(request, leave_type) for request, leave_type in rows]


@router.post("/leave/requests", response_model=LeaveRequestResponse, status_code=status.HTTP_201_CREATED)
def request_leave(
    payload: LeaveRequestCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    _: Principal = Depends(require_permission("leaves.apply.self")),
    __: None = Depends(require_csrf),
) -> LeaveRequestResponse:
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="End date must be on or after start date")
    if payload.start_date < datetime.now(timezone.utc).date():
        raise HTTPException(status_code=422, detail="Leave must start today or in the future")
    if payload.start_date.year != payload.end_date.year:
        raise HTTPException(status_code=422, detail="Submit separate requests for different calendar years")
    leave_type = db.get(LeaveType, payload.leave_type_id)
    if leave_type is None or not leave_type.is_active:
        raise HTTPException(status_code=404, detail="Leave type not found")
    holidays = set(
        db.scalars(
            select(Holiday.holiday_date).where(
                Holiday.holiday_date.between(payload.start_date, payload.end_date),
                Holiday.is_active.is_(True),
                (Holiday.department_id.is_(None))
                | (Holiday.department_id == select(EmployeeProfile.department_id).where(
                    EmployeeProfile.user_id == principal.user.id
                ).scalar_subquery()),
            )
        ).all()
    )
    requested_days = _weekdays(payload.start_date, payload.end_date, holidays)
    if requested_days == 0:
        raise HTTPException(status_code=422, detail="The selected range contains no working days")

    db.scalar(select(User.id).where(User.id == principal.user.id).with_for_update())
    existing = db.scalar(
        select(LeaveRequest.id).where(
            LeaveRequest.user_id == principal.user.id,
            LeaveRequest.status.in_(["pending", "approved"]),
            LeaveRequest.start_date <= payload.end_date,
            LeaveRequest.end_date >= payload.start_date,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Leave dates overlap an existing request")
    year = payload.start_date.year
    balance = db.scalar(
        select(LeaveBalance)
        .where(
            LeaveBalance.user_id == principal.user.id,
            LeaveBalance.leave_type_id == leave_type.id,
            LeaveBalance.year == year,
        )
        .with_for_update()
    )
    if balance is None:
        balance = LeaveBalance(
            user_id=principal.user.id,
            leave_type_id=leave_type.id,
            year=year,
            allocated_days=leave_type.annual_allowance,
        )
        db.add(balance)
        db.flush()
    pending = db.scalar(
        select(func.coalesce(func.sum(LeaveRequest.requested_days), 0)).where(
            LeaveRequest.user_id == principal.user.id,
            LeaveRequest.leave_type_id == leave_type.id,
            LeaveRequest.status == "pending",
            LeaveRequest.start_date >= date(year, 1, 1),
            LeaveRequest.end_date <= date(year, 12, 31),
        )
    ) or Decimal("0")
    if balance.allocated_days - balance.used_days - pending < requested_days:
        raise HTTPException(status_code=409, detail="Insufficient leave balance")

    leave_request = LeaveRequest(
        user_id=principal.user.id,
        leave_type_id=leave_type.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        requested_days=requested_days,
    )
    db.add(leave_request)
    db.commit()
    db.refresh(leave_request)
    return _leave_request_response(leave_request, leave_type)


@router.get("/leave/requests/pending", response_model=list[LeaveRequestResponse])
def pending_leave_requests(
    principal: CurrentPrincipal,
    db: DbSession,
) -> list[LeaveRequestResponse]:
    if principal.role.key == "admin" and has_permission(
        db, principal.user.id, principal.role.id, "leaves.approve.all"
    ):
        rows = db.execute(
            select(LeaveRequest, LeaveType)
            .join(LeaveType)
            .where(LeaveRequest.status == "pending")
            .order_by(LeaveRequest.created_at)
        ).all()
    elif principal.role.key == "team_lead" and has_permission(
        db, principal.user.id, principal.role.id, "leaves.approve.team"
    ):
        team_ids = _team_scope_query(principal.user.id)
        rows = db.execute(
            select(LeaveRequest, LeaveType)
            .join(LeaveType)
            .join(EmployeeProfile, EmployeeProfile.user_id == LeaveRequest.user_id)
            .join(team_members, team_members.c.user_id == EmployeeProfile.user_id)
            .where(
                LeaveRequest.status == "pending",
                team_members.c.team_id.in_(team_ids),
            )
            .order_by(LeaveRequest.created_at)
        ).all()
    else:
        raise HTTPException(status_code=403, detail="Permission denied")
    return [_leave_request_response(request, leave_type) for request, leave_type in rows]


@router.post("/leave/requests/{request_id}/decision", response_model=LeaveRequestResponse)
def decide_leave_request(
    request_id: UUID,
    payload: LeaveDecision,
    http_request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    _: None = Depends(require_csrf),
) -> LeaveRequestResponse:
    if payload.decision == "rejected" and not (payload.reason and payload.reason.strip()):
        raise HTTPException(status_code=422, detail="A reason is required when rejecting leave")
    if principal.role.key not in {"admin", "team_lead"}:
        raise HTTPException(status_code=403, detail="Permission denied")
    permission_key = "leaves.approve.all" if principal.role.key == "admin" else "leaves.approve.team"
    if not has_permission(db, principal.user.id, principal.role.id, permission_key):
        raise HTTPException(status_code=403, detail="Permission denied")
    request = db.scalar(select(LeaveRequest).where(LeaveRequest.id == request_id).with_for_update())
    if request is None or request.status != "pending" or request.user_id == principal.user.id:
        raise HTTPException(status_code=404, detail="Pending leave request not found")
    if principal.role.key == "team_lead" and not _user_in_lead_team(db, principal.user.id, request.user_id):
        raise HTTPException(status_code=403, detail="Permission denied")
    leave_type = db.get(LeaveType, request.leave_type_id)
    if leave_type is None:
        raise HTTPException(status_code=404, detail="Leave type not found")

    now = datetime.now(timezone.utc)
    request.status = payload.decision
    db.add(
        LeaveApproval(
            leave_request_id=request.id,
            approver_id=principal.user.id,
            decision=payload.decision,
            reason=payload.reason.strip() if payload.reason else None,
            decided_at=now,
        )
    )
    if payload.decision == "approved":
        balance = db.scalar(
            select(LeaveBalance)
            .where(
                LeaveBalance.user_id == request.user_id,
                LeaveBalance.leave_type_id == leave_type.id,
                LeaveBalance.year == request.start_date.year,
            )
            .with_for_update()
        )
        if balance is None or balance.allocated_days - balance.used_days < request.requested_days:
            raise HTTPException(status_code=409, detail="Leave balance changed; request cannot be approved")
        balance.used_days += request.requested_days
    record_audit(
        db,
        http_request,
        actor_id=principal.user.id,
        action=f"leave.request.{payload.decision}",
        resource_type="leave_request",
        resource_id=request.id,
        old_values={"status": "pending"},
        new_values={"status": payload.decision, "reason": payload.reason},
    )
    db.commit()
    return _leave_request_response(request, leave_type)