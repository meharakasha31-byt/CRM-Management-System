from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.security import decrypt_totp_secret, password_hash
from app.cli import reset_admin_mfa_for_email
from app.db.database import SessionLocal
from app.main import app
from app.models.identity import (
    AuthSession,
    LoginHistory,
    MfaChallenge,
    MfaRecoveryCode,
    MfaSetting,
    RefreshToken,
    Role,
    User,
)
from app.models.audit import AuditLog
from app.models.attendance import Attendance, AttendanceCorrection, Holiday, LeaveApproval, LeaveBalance, LeaveRequest, LeaveType, WorkingShift
from app.models.organization import EmployeeProfile


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, UUID, str]]:
    monkeypatch.setattr(settings, "auth_secret_key", SecretStr("test-auth-secret-" + "x" * 48))
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode("ascii")))
    email = f"test-{uuid4().hex}@example.com"
    user_id: UUID
    with SessionLocal() as db:
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert employee_role is not None
        user = User(
            email=email,
            password_hash=password_hash.hash("Correct-Horse-42!"),
            display_name="Test User",
        )
        user.roles.append(employee_role)
        db.add(user)
        db.commit()
        user_id = user.id

    client = TestClient(app)
    yield client, user_id, email

    with SessionLocal() as db:
        prior_test_employees = db.scalars(
            select(User).where(
                User.display_name == "New Employee",
                User.email.like("new-%@example.com"),
            )
        ).all()
        for employee in prior_test_employees:
            profile = db.get(EmployeeProfile, employee.id)
            if profile is not None:
                db.delete(profile)
            db.delete(employee)
        user = db.get(User, user_id)
        if user is not None:
            db.query(LeaveApproval).filter(
                LeaveApproval.leave_request_id.in_(
                    select(LeaveRequest.id).where(LeaveRequest.user_id == user_id)
                )
            ).delete(synchronize_session=False)
            db.query(LeaveRequest).filter(LeaveRequest.user_id == user_id).delete()
            db.query(LeaveBalance).filter(LeaveBalance.user_id == user_id).delete()
            db.query(AttendanceCorrection).filter(AttendanceCorrection.user_id == user_id).delete()
            db.query(Attendance).filter(Attendance.user_id == user_id).delete()
            test_leave_types = db.scalars(
                select(LeaveType).where(LeaveType.key.like("test-%"))
            ).all()
            for leave_type in test_leave_types:
                if db.scalar(select(LeaveBalance.id).where(LeaveBalance.leave_type_id == leave_type.id)) is None:
                    db.delete(leave_type)
            db.delete(user)
        db.query(LoginHistory).filter(LoginHistory.email_attempted == email).delete()
        db.commit()


def _csrf(client: TestClient) -> str:
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_login_checks_selected_role_and_revokes_logout_session(auth_client) -> None:
    client, _, email = auth_client
    csrf = _csrf(client)
    headers = {"X-CSRF-Token": csrf}

    wrong_role = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers=headers,
    )
    assert wrong_role.status_code == 401, wrong_role.text

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers=headers,
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"]["key"] == "employee"
    assert "httponly" in login.headers.get("set-cookie", "").lower()
    assert client.get("/api/v1/auth/me").json()["authenticated"] is True

    logout = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert logout.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_admin_login_requires_totp_and_rotated_token_replay_revokes_session(auth_client) -> None:
    client, user_id, email = auth_client
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        user = db.get(User, user_id)
        assert admin_role is not None and user is not None
        user.roles.append(admin_role)
        db.commit()

    csrf = _csrf(client)
    headers = {"X-CSRF-Token": csrf}
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers=headers,
    )
    assert login.status_code == 200
    assert login.json()["enrollment_required"] is True
    assert login.json()["qr_code_data_url"].startswith("data:image/png;base64,")
    assert client.get("/api/v1/auth/me").status_code == 401

    with SessionLocal() as db:
        setting = db.get(MfaSetting, user_id)
        assert setting is not None and setting.secret_ciphertext is not None
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()

    verified = client.post("/api/v1/auth/mfa/verify", json={"code": code}, headers=headers)
    assert verified.status_code == 200
    recovery_codes = verified.json()["recovery_codes"]
    assert len(recovery_codes) == 10
    assert "no-store" in verified.headers.get("cache-control", "")
    assert client.get("/api/v1/auth/me").json()["user"]["role"]["key"] == "admin"
    authenticated_headers = {"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")}

    old_refresh = client.cookies.get("deepvision_refresh")
    assert old_refresh
    refreshed = client.post("/api/v1/auth/refresh", headers=authenticated_headers)
    assert refreshed.status_code == 200
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
        cookies={"deepvision_refresh": old_refresh},
    )
    assert replay.status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


def test_admin_mfa_reset_requires_exact_confirmation_and_shows_new_qr(auth_client) -> None:
    client, user_id, email = auth_client
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        user = db.get(User, user_id)
        assert admin_role is not None and user is not None
        user.roles.append(admin_role)
        setting = MfaSetting(
            user_id=user_id,
            secret_ciphertext=b"existing-secret-ciphertext",
            is_enabled=True,
            enrolled_at=now,
        )
        auth_session = AuthSession(
            user_id=user_id,
            role_id=admin_role.id,
            expires_at=now + timedelta(days=1),
        )
        db.add_all([setting, auth_session])
        db.flush()
        db.add_all([
            RefreshToken(
                session_id=auth_session.id,
                token_hash=f"refresh-{uuid4()}",
                expires_at=now + timedelta(days=1),
            ),
            MfaChallenge(
                user_id=user_id,
                role_id=admin_role.id,
                token_hash=f"challenge-{uuid4()}",
                setup_required=False,
                expires_at=now + timedelta(minutes=5),
            ),
            MfaRecoveryCode(user_id=user_id, code_hash=f"recovery-{uuid4()}"),
        ])
        db.commit()

        assert reset_admin_mfa_for_email(db, email, "wrong@example.com") == "confirmation_mismatch"
        assert db.get(MfaSetting, user_id).is_enabled is True
        assert reset_admin_mfa_for_email(db, email, email) == "reset"
        assert db.get(MfaSetting, user_id).is_enabled is False
        assert db.get(MfaSetting, user_id).secret_ciphertext is None
        assert db.get(AuthSession, auth_session.id).revoked_at is not None
        assert db.scalar(select(MfaChallenge.id).where(MfaChallenge.user_id == user_id)) is None
        assert db.scalar(select(MfaRecoveryCode.id).where(MfaRecoveryCode.user_id == user_id)) is None

    csrf = _csrf(client)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200
    assert login.json()["enrollment_required"] is True
    assert login.json()["qr_code_data_url"].startswith("data:image/png;base64,")


def test_mixed_privilege_account_cannot_choose_lower_role_to_skip_mfa(auth_client) -> None:
    client, user_id, email = auth_client
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        user = db.get(User, user_id)
        assert admin_role is not None and user is not None
        user.roles.append(admin_role)
        db.commit()

    csrf = _csrf(client)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert response.json()["mfa_required"] is True
    assert response.json()["enrollment_required"] is True


def test_employee_profile_and_directory_are_scoped(auth_client) -> None:
    client, _, email = auth_client
    csrf = _csrf(client)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200

    directory = client.get("/api/v1/employees/directory")
    assert directory.status_code == 200
    own_entry = next(item for item in directory.json() if item["email"] == email)
    assert "phone" not in own_entry
    assert "address" not in own_entry

    denied = client.get("/api/v1/employees")
    assert denied.status_code == 403

    csrf = client.cookies.get("deepvision_csrf", "")
    updated = client.patch(
        "/api/v1/employees/me",
        json={"theme_preference": "dark"},
        headers={"X-CSRF-Token": csrf},
    )
    assert updated.status_code == 200
    assert updated.json()["theme_preference"] == "dark"


def test_admin_can_create_employee_after_totp(auth_client) -> None:
    client, user_id, email = auth_client
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        user = db.get(User, user_id)
        assert admin_role is not None and user is not None
        user.roles.append(admin_role)
        db.commit()

    csrf = _csrf(client)
    headers = {"X-CSRF-Token": csrf}
    challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers=headers,
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, user_id)
        assert setting and setting.secret_ciphertext
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert verified.status_code == 200

    created = client.post(
        "/api/v1/employees",
        json={
            "email": f"new-{uuid4().hex}@example.com",
            "display_name": "New Employee",
            "password": "Strong-Employee-42!",
            "role_key": "employee",
            "employee_code": f"EMP-{uuid4().hex[:8].upper()}",
        },
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "employee"


def test_attendance_and_leave_use_persisted_self_data(auth_client) -> None:
    client, user_id, email = auth_client
    csrf = _csrf(client)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")}

    check_in = client.post("/api/v1/attendance/check-in", headers=headers)
    assert check_in.status_code == 201
    duplicate = client.post(
        "/api/v1/attendance/check-in",
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert duplicate.status_code == 409
    check_out = client.post(
        "/api/v1/attendance/check-out",
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert check_out.status_code == 200
    assert check_out.json()["check_in_at"] is not None
    assert check_out.json()["check_out_at"] is not None

    leave_type_key = f"test-{uuid4().hex[:12]}"
    with SessionLocal() as db:
        leave_type = LeaveType(
            key=leave_type_key,
            name=f"Test Leave {uuid4().hex[:8]}",
            annual_allowance=Decimal("8"),
        )
        db.add(leave_type)
        db.commit()
        leave_type_id = leave_type.id
    next_day = date.today() + timedelta(days=1)
    while next_day.weekday() >= 5:
        next_day += timedelta(days=1)

    request = client.post(
        "/api/v1/leave/requests",
        json={
            "leave_type_id": str(leave_type_id),
            "start_date": next_day.isoformat(),
            "end_date": next_day.isoformat(),
            "reason": "Personal appointment",
        },
        headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
    )
    assert request.status_code == 201, request.text
    assert request.json()["requested_days"] == "1.00"
    my_requests = client.get("/api/v1/leave/me/requests")
    assert my_requests.status_code == 200
    assert my_requests.json()[0]["user_id"] == str(user_id)
    balances = client.get("/api/v1/leave/me/balances")
    balance = next(item for item in balances.json() if item["leave_type"].startswith("Test Leave"))
    assert balance["pending_days"] == "1.00"
    assert balance["available_days"] == "7.00"


def test_admin_leave_review_requires_rejection_reason_and_updates_balance(auth_client) -> None:
    client, admin_id, admin_email = auth_client
    leave_type_key = f"test-{uuid4().hex[:12]}"
    requester_email = f"leave-requester-{uuid4().hex}@example.com"
    request_ids: list[UUID] = []
    requester_id: UUID | None = None
    leave_type_id: UUID | None = None

    with SessionLocal() as db:
        admin = db.get(User, admin_id)
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert admin is not None and admin_role is not None and employee_role is not None
        admin.roles.append(admin_role)
        requester = User(
            email=requester_email,
            display_name="Leave Requester",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[employee_role],
        )
        leave_type = LeaveType(key=leave_type_key, name=f"Test Leave {uuid4().hex[:8]}", annual_allowance=Decimal("4"))
        db.add_all([requester, leave_type])
        db.flush()
        requester_id = requester.id
        leave_type_id = leave_type.id
        leave_year = date.today().year
        db.add(LeaveBalance(
            user_id=requester.id,
            leave_type_id=leave_type.id,
            year=leave_year,
            allocated_days=Decimal("4"),
            used_days=Decimal("0"),
        ))
        first_date = date.today() + timedelta(days=10)
        second_date = first_date + timedelta(days=2)
        requests = [
            LeaveRequest(
                user_id=requester.id,
                leave_type_id=leave_type.id,
                start_date=first_date,
                end_date=first_date,
                requested_days=Decimal("1"),
                reason="Family appointment",
            ),
            LeaveRequest(
                user_id=requester.id,
                leave_type_id=leave_type.id,
                start_date=second_date,
                end_date=second_date,
                requested_days=Decimal("1"),
                reason="Personal appointment",
            ),
        ]
        db.add_all(requests)
        db.flush()
        request_ids = [request.id for request in requests]
        db.commit()

    try:
        challenge = client.post(
            "/api/v1/auth/login",
            json={"email": admin_email, "password": "Correct-Horse-42!", "selected_role": "admin"},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert challenge.status_code == 200
        with SessionLocal() as db:
            setting = db.get(MfaSetting, admin_id)
            assert setting is not None and setting.secret_ciphertext is not None
            code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={"code": code},
            headers={"X-CSRF-Token": client.cookies.get("deepvision_csrf", "")},
        )
        assert verified.status_code == 200

        pending = client.get("/api/v1/leave/requests/pending")
        assert pending.status_code == 200, pending.text
        visible_requests = [item for item in pending.json() if item["id"] in {str(value) for value in request_ids}]
        assert len(visible_requests) == 2
        assert all(item["user_id"] == str(requester_id) for item in visible_requests)

        csrf = client.cookies.get("deepvision_csrf", "")
        rejected_without_reason = client.post(
            f"/api/v1/leave/requests/{request_ids[0]}/decision",
            json={"decision": "rejected"},
            headers={"X-CSRF-Token": csrf},
        )
        assert rejected_without_reason.status_code == 422

        approved = client.post(
            f"/api/v1/leave/requests/{request_ids[1]}/decision",
            json={"decision": "approved"},
            headers={"X-CSRF-Token": csrf},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"

        rejected = client.post(
            f"/api/v1/leave/requests/{request_ids[0]}/decision",
            json={"decision": "rejected", "reason": "Coverage is unavailable on that date."},
            headers={"X-CSRF-Token": csrf},
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "rejected"

        with SessionLocal() as db:
            balance = db.scalar(select(LeaveBalance).where(
                LeaveBalance.user_id == requester_id,
                LeaveBalance.leave_type_id == leave_type_id,
                LeaveBalance.year == date.today().year,
            ))
            assert balance is not None
            assert balance.used_days == Decimal("1.00")
    finally:
        with SessionLocal() as db:
            db.query(LeaveApproval).filter(LeaveApproval.leave_request_id.in_(request_ids)).delete(synchronize_session=False)
            db.query(LeaveRequest).filter(LeaveRequest.id.in_(request_ids)).delete(synchronize_session=False)
            if requester_id is not None:
                db.query(LeaveBalance).filter(LeaveBalance.user_id == requester_id).delete(synchronize_session=False)
                requester = db.get(User, requester_id)
                if requester is not None:
                    db.delete(requester)
            if leave_type_id is not None:
                leave_type = db.get(LeaveType, leave_type_id)
                if leave_type is not None:
                    db.delete(leave_type)
            db.commit()


def test_admin_can_update_and_deactivate_shift(auth_client) -> None:
    client, user_id, email = auth_client
    shift_name = f"Test Shift {uuid4().hex[:8]}"
    shift_id: UUID | None = None
    employee_id: UUID | None = None
    employee_email = f"shift-employee-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        user = db.get(User, user_id)
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert user is not None and admin_role is not None and employee_role is not None
        user.roles.append(admin_role)
        employee = User(
            email=employee_email,
            display_name="Shift Employee",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[employee_role],
        )
        db.add(employee)
        db.commit()
        employee_id = employee.id

    challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, user_id)
        assert setting is not None and setting.secret_ciphertext is not None
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert verified.status_code == 200

    try:
        created = client.post(
            "/api/v1/attendance/shifts",
            json={"name": shift_name, "starts_at": "08:00:00", "ends_at": "16:00:00", "grace_minutes": 10},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert created.status_code == 201, created.text
        shift_id = UUID(created.json()["id"])
        invalid = client.patch(
            f"/api/v1/attendance/shifts/{shift_id}",
            json={"starts_at": "09:00:00", "ends_at": "09:00:00"},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert invalid.status_code == 422
        updated = client.patch(
            f"/api/v1/attendance/shifts/{shift_id}",
            json={"starts_at": "09:00:00", "ends_at": "17:30:00", "grace_minutes": 15},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["starts_at"] == "09:00:00"
        assert updated.json()["ends_at"] == "17:30:00"
        deactivated = client.patch(
            f"/api/v1/attendance/shifts/{shift_id}",
            json={"is_active": False},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert deactivated.status_code == 200
        assert deactivated.json()["is_active"] is False
        employee_client = TestClient(app)
        employee_login = employee_client.post(
            "/api/v1/auth/login",
                json={"email": employee_email, "password": "Correct-Horse-42!", "selected_role": "employee"},
            headers={"X-CSRF-Token": _csrf(employee_client)},
        )
        assert employee_login.status_code == 200
        denied = employee_client.patch(
            f"/api/v1/attendance/shifts/{shift_id}",
            json={"is_active": True},
            headers={"X-CSRF-Token": _csrf(employee_client)},
        )
        assert denied.status_code == 403
        with SessionLocal() as db:
            audit_rows = db.scalars(
                select(AuditLog).where(
                    AuditLog.resource_type == "shift",
                    AuditLog.resource_id == shift_id,
                    AuditLog.action == "attendance.shift.updated",
                )
            ).all()
            assert len(audit_rows) == 2
    finally:
        with SessionLocal() as db:
            if shift_id is not None:
                shift = db.get(WorkingShift, shift_id)
                if shift is not None:
                    db.delete(shift)
            if employee_id is not None:
                db.query(AuthSession).filter(AuthSession.user_id == employee_id).delete(synchronize_session=False)
                employee = db.get(User, employee_id)
                if employee is not None:
                    db.delete(employee)
            db.commit()


def test_admin_can_update_and_deactivate_holiday(auth_client) -> None:
    client, user_id, email = auth_client
    holiday_id: UUID | None = None
    holiday_date = date.today() + timedelta(days=30)
    with SessionLocal() as db:
        user = db.get(User, user_id)
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        assert user is not None and admin_role is not None
        user.roles.append(admin_role)
        db.commit()

    challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, user_id)
        assert setting is not None and setting.secret_ciphertext is not None
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert verified.status_code == 200

    try:
        created = client.post(
            "/api/v1/attendance/holidays",
            json={"holiday_date": holiday_date.isoformat(), "name": "Test Holiday"},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert created.status_code == 201, created.text
        holiday_id = UUID(created.json()["id"])
        duplicate = client.post(
            "/api/v1/attendance/holidays",
            json={"holiday_date": holiday_date.isoformat(), "name": "Duplicate Holiday"},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert duplicate.status_code == 409
        updated = client.patch(
            f"/api/v1/attendance/holidays/{holiday_id}",
            json={"name": "Updated Test Holiday", "is_active": False},
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "Updated Test Holiday"
        assert updated.json()["is_active"] is False
        listed = client.get("/api/v1/attendance/holidays")
        assert listed.status_code == 200
        assert next(item for item in listed.json() if item["id"] == str(holiday_id))["is_active"] is False
        with SessionLocal() as db:
            holiday = db.get(Holiday, holiday_id)
            assert holiday is not None and not holiday.is_active
            audit_rows = db.scalars(
                select(AuditLog).where(
                    AuditLog.resource_type == "holiday",
                    AuditLog.resource_id == holiday_id,
                    AuditLog.action == "attendance.holiday.updated",
                )
            ).all()
            assert len(audit_rows) == 1
    finally:
        if holiday_id is not None:
            with SessionLocal() as db:
                holiday = db.get(Holiday, holiday_id)
                if holiday is not None:
                    db.delete(holiday)
                db.commit()