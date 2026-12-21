from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.security import decrypt_totp_secret, password_hash
from app.db.database import SessionLocal
from app.main import app
from app.models.collaboration import (
    Announcement,
    AnnouncementRead,
    ApprovalRequest,
    ApprovalStep,
    Meeting,
    MeetingActionItem,
    MeetingNote,
    MeetingParticipant,
    Notification,
)
from app.models.identity import MfaSetting, Role, User, user_roles
from app.models.organization import Department, Team, team_members


@pytest.fixture
def collaboration_clients(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, TestClient, TestClient, UUID, UUID, UUID, UUID]]:
    monkeypatch.setattr(settings, "auth_secret_key", SecretStr("test-auth-secret-" + "x" * 48))
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode("ascii")))
    emails = [f"{name}-{uuid4().hex}@example.com" for name in ("admin", "employee", "lead")]
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        lead_role = db.scalar(select(Role).where(Role.key == "team_lead"))
        assert admin_role and employee_role and lead_role
        admin = User(email=emails[0], display_name="Collaboration Admin", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[admin_role])
        employee = User(email=emails[1], display_name="Meeting Employee", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[employee_role])
        lead = User(email=emails[2], display_name="Team Meeting Lead", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[lead_role])
        department = Department(name=f"Test department {uuid4().hex[:8]}", code=f"T{uuid4().hex[:8]}")
        db.add_all([admin, employee, lead, department])
        db.flush()
        team = Team(name=f"Test team {uuid4().hex[:8]}", department_id=department.id)
        db.add(team)
        db.flush()
        db.execute(team_members.insert(), [
            {"team_id": team.id, "user_id": employee.id},
            {"team_id": team.id, "user_id": lead.id},
        ])
        db.commit()
        user_ids = (admin.id, employee.id, lead.id)
        lead_id = lead.id
        team_id = team.id
        department_id = department.id

    yield TestClient(app), TestClient(app), TestClient(app), user_ids[0], user_ids[1], lead_id, team_id

    with SessionLocal() as db:
        meeting_ids = list(db.scalars(select(Meeting.id).where(Meeting.title.like("Test meeting %"))).all())
        announcement_ids = list(db.scalars(select(Announcement.id).where(Announcement.title.like("Test notice %"))).all())
        if meeting_ids:
            db.query(MeetingActionItem).filter(MeetingActionItem.meeting_id.in_(meeting_ids)).delete(synchronize_session=False)
            db.query(MeetingNote).filter(MeetingNote.meeting_id.in_(meeting_ids)).delete(synchronize_session=False)
            db.query(MeetingParticipant).filter(MeetingParticipant.meeting_id.in_(meeting_ids)).delete(synchronize_session=False)
            db.query(Meeting).filter(Meeting.id.in_(meeting_ids)).delete(synchronize_session=False)
        if announcement_ids:
            db.query(AnnouncementRead).filter(AnnouncementRead.announcement_id.in_(announcement_ids)).delete(synchronize_session=False)
            db.query(Announcement).filter(Announcement.id.in_(announcement_ids)).delete(synchronize_session=False)
        approval_ids = list(
            db.scalars(
                select(ApprovalRequest.id).where(ApprovalRequest.requested_by_id.in_(user_ids))
            ).all()
        )
        if approval_ids:
            db.query(ApprovalStep).filter(ApprovalStep.approval_request_id.in_(approval_ids)).delete(synchronize_session=False)
            db.query(ApprovalRequest).filter(ApprovalRequest.id.in_(approval_ids)).delete(synchronize_session=False)
        db.query(Notification).filter(Notification.recipient_id.in_(user_ids)).delete(synchronize_session=False)
        db.execute(team_members.delete().where(team_members.c.team_id == team_id))
        db.execute(user_roles.delete().where(user_roles.c.user_id.in_(user_ids)))
        db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
        db.query(Team).filter(Team.id == team_id).delete(synchronize_session=False)
        db.query(Department).filter(Department.id == department_id).delete(synchronize_session=False)
        db.commit()


def _csrf(client: TestClient) -> str:
    return client.get("/api/v1/auth/csrf").json()["csrf_token"]


def _admin_login(client: TestClient, user_id: UUID) -> None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        assert user is not None
        email = user.email
    challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, user_id)
        assert setting and setting.secret_ciphertext
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    response = client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert response.status_code == 200


def _employee_login(client: TestClient, user_id: UUID, role_key: str = "employee") -> None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        assert user is not None
        email = user.email
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": role_key},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert response.status_code == 200


def test_meetings_announcements_notifications_and_scope(collaboration_clients) -> None:
    admin, employee, lead, admin_id, employee_id, lead_id, team_id = collaboration_clients
    _admin_login(admin, admin_id)

    starts = datetime.now(timezone.utc) + timedelta(days=1)
    meeting = admin.post(
        "/api/v1/meetings",
        json={
            "title": f"Test meeting {uuid4().hex[:8]}",
            "agenda": "Review deliverables",
            "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(hours=1)).isoformat(),
            "visibility": "team",
            "team_id": str(team_id),
            "participant_ids": [str(employee_id), str(lead_id)],
        },
        headers={"X-CSRF-Token": _csrf(admin)},
    )
    assert meeting.status_code == 201, meeting.text
    meeting_id = meeting.json()["id"]

    _employee_login(employee, employee_id)
    employee_meetings = employee.get("/api/v1/meetings")
    assert employee_meetings.status_code == 200
    assert any(item["id"] == meeting_id for item in employee_meetings.json())
    notifications = employee.get("/api/v1/notifications")
    assert notifications.status_code == 200
    assert any(item["resource_id"] == meeting_id for item in notifications.json())

    response = employee.post(
        f"/api/v1/meetings/{meeting_id}/response",
        json={"status": "accepted"},
        headers={"X-CSRF-Token": _csrf(employee)},
    )
    assert response.status_code == 204
    note = employee.post(
        f"/api/v1/meetings/{meeting_id}/notes",
        json={"body": "Shared meeting summary", "is_private": False},
        headers={"X-CSRF-Token": _csrf(employee)},
    )
    assert note.status_code == 201
    employee_private_note = employee.post(
        f"/api/v1/meetings/{meeting_id}/notes",
        json={"body": "Employee private note", "is_private": True},
        headers={"X-CSRF-Token": _csrf(employee)},
    )
    assert employee_private_note.status_code == 403

    company_notice = admin.post(
        "/api/v1/announcements",
        json={"title": f"Test notice {uuid4().hex[:8]}", "body": "Company update", "scope_type": "company"},
        headers={"X-CSRF-Token": _csrf(admin)},
    )
    assert company_notice.status_code == 201, company_notice.text
    announcement_id = company_notice.json()["id"]
    notices = employee.get("/api/v1/announcements")
    assert notices.status_code == 200
    assert any(item["id"] == announcement_id and not item["is_read"] for item in notices.json())
    assert employee.post(
        f"/api/v1/announcements/{announcement_id}/read",
        headers={"X-CSRF-Token": _csrf(employee)},
    ).status_code == 204
    assert any(item["id"] == announcement_id and item["is_read"] for item in employee.get("/api/v1/announcements").json())

    _employee_login(lead, lead_id, "team_lead")
    lead_private_note = lead.post(
        f"/api/v1/meetings/{meeting_id}/notes",
        json={"body": "Lead-only planning note", "is_private": True},
        headers={"X-CSRF-Token": _csrf(lead)},
    )
    assert lead_private_note.status_code == 201, lead_private_note.text
    employee_notes = employee.get(f"/api/v1/meetings/{meeting_id}/notes")
    assert employee_notes.status_code == 200
    assert all(item["id"] != lead_private_note.json()["id"] for item in employee_notes.json())
    admin_notes = admin.get(f"/api/v1/meetings/{meeting_id}/notes")
    assert any(item["id"] == lead_private_note.json()["id"] for item in admin_notes.json())
    team_notice = lead.post(
        "/api/v1/announcements",
        json={
            "title": f"Test notice {uuid4().hex[:8]}",
            "body": "Team-specific delivery update",
            "scope_type": "team",
            "scope_id": str(team_id),
        },
        headers={"X-CSRF-Token": _csrf(lead)},
    )
    assert team_notice.status_code == 201, team_notice.text
    assert any(item["id"] == team_notice.json()["id"] for item in employee.get("/api/v1/announcements").json())

    approval = lead.post(
        "/api/v1/approvals",
        json={
            "request_type": "team_project_review",
            "resource_type": "project",
            "scope_type": "team",
            "scope_id": str(team_id),
            "payload": {"summary": "Approve the scheduled delivery plan"},
            "approver_ids": [str(admin_id)],
        },
        headers={"X-CSRF-Token": _csrf(lead)},
    )
    assert approval.status_code == 201, approval.text
    decision = admin.post(
        f"/api/v1/approvals/{approval.json()['id']}/decision",
        json={"decision": "approved", "reason": "Reviewed team scope"},
        headers={"X-CSRF-Token": _csrf(admin)},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "approved"

    outsider_email = f"outsider-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        outsider = User(email=outsider_email, display_name="Outside Team", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[employee_role])
        db.add(outsider)
        db.commit()
        outsider_id = outsider.id
    outsider_client = TestClient(app)
    _employee_login(outsider_client, outsider_id)
    assert all(item["id"] != team_notice.json()["id"] for item in outsider_client.get("/api/v1/announcements").json())
    with SessionLocal() as db:
        outsider = db.get(User, outsider_id)
        if outsider:
            db.delete(outsider)
        db.commit()