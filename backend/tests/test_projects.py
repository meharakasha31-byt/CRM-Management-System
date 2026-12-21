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
from app.models.collaboration import ApprovalRequest, ApprovalStep, Notification
from app.models.identity import AuthSession, MfaSetting, Role, User
from app.models.organization import Department, Team, team_members
from app.models.projects import (
    Project,
    ProjectMembership,
    Task,
    TaskComment,
    TaskHistory,
    TimeLog,
)


@pytest.fixture
def project_clients(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, TestClient, UUID, UUID]]:
    monkeypatch.setattr(settings, "auth_secret_key", SecretStr("test-auth-secret-" + "x" * 48))
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode("ascii")))
    admin_email = f"admin-{uuid4().hex}@example.com"
    employee_email = f"employee-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert admin_role is not None and employee_role is not None
        admin = User(
            email=admin_email,
            display_name="Project Admin",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[admin_role, employee_role],
        )
        employee = User(
            email=employee_email,
            display_name="Unassigned Employee",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[employee_role],
        )
        db.add_all([admin, employee])
        db.commit()
        admin_id = admin.id
        employee_id = employee.id

    admin_client = TestClient(app)
    employee_client = TestClient(app)
    yield admin_client, employee_client, admin_id, employee_id

    with SessionLocal() as db:
        test_projects = db.scalars(
            select(Project).where(Project.name.like("Test project %"))
        ).all()
        project_ids = [project.id for project in test_projects]
        task_ids = list(db.scalars(select(Task.id).where(Task.project_id.in_(project_ids))).all()) if project_ids else []
        if task_ids:
            db.query(TaskComment).filter(TaskComment.task_id.in_(task_ids)).delete(synchronize_session=False)
            db.query(TaskHistory).filter(TaskHistory.task_id.in_(task_ids)).delete(synchronize_session=False)
            db.query(TimeLog).filter(TimeLog.task_id.in_(task_ids)).delete(synchronize_session=False)
            db.query(Task).filter(Task.parent_task_id.in_(task_ids)).delete(synchronize_session=False)
            db.query(Task).filter(Task.id.in_(task_ids)).delete(synchronize_session=False)
        if project_ids:
            db.query(ProjectMembership).filter(ProjectMembership.project_id.in_(project_ids)).delete(synchronize_session=False)
            db.query(Project).filter(Project.id.in_(project_ids)).delete(synchronize_session=False)
        for user_id in (admin_id, employee_id):
            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)
        db.commit()


def csrf(client: TestClient) -> str:
    return client.get("/api/v1/auth/csrf").json()["csrf_token"]


def login_employee(client: TestClient, email: str) -> None:
    client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers={"X-CSRF-Token": csrf(client)},
    ).raise_for_status()


def test_project_task_access_is_membership_scoped(project_clients) -> None:
    admin_client, employee_client, admin_id, employee_id = project_clients
    admin_email = admin_client.get("/api/v1/auth/csrf").status_code
    assert admin_email == 200
    with SessionLocal() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        email = admin.email

    challenge = admin_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, admin_id)
        assert setting and setting.secret_ciphertext
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    verified = admin_client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert verified.status_code == 200

    project = admin_client.post(
        "/api/v1/projects",
        json={"name": f"Test project {uuid4().hex[:8]}", "member_ids": [str(admin_id)]},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert project.status_code == 201, project.text
    project_data = project.json()
    project_update = admin_client.patch(
        f"/api/v1/projects/{project_data['id']}",
        json={"description": "Updated project description", "priority": "urgent"},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert project_update.status_code == 200, project_update.text
    assert project_update.json()["description"] == "Updated project description"
    assert project_update.json()["priority"] == "urgent"
    task = admin_client.post(
        "/api/v1/tasks",
        json={
            "title": "Assigned work item",
            "project_id": project_data["id"],
            "assigned_to_id": str(admin_id),
        },
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    child_task = admin_client.post(
        "/api/v1/tasks",
        json={"title": "Child work item", "project_id": project_data["id"], "parent_task_id": task_id},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert child_task.status_code == 201, child_task.text
    assert child_task.json()["parent_task_id"] == task_id

    unknown_parent = admin_client.post(
        "/api/v1/tasks",
        json={"title": "Invalid parent task", "project_id": project_data["id"], "parent_task_id": str(uuid4())},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert unknown_parent.status_code == 404
    wrong_project_parent = admin_client.post(
        "/api/v1/tasks",
        json={"title": "Mismatched parent task", "parent_task_id": task_id},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert wrong_project_parent.status_code == 422

    assigned = admin_client.post(
        "/api/v1/projects/%s/members" % project_data["id"],
        json={"user_id": str(employee_id)},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert assigned.status_code == 204
    project_members = admin_client.get(f"/api/v1/projects/{project_data['id']}/members")
    assert project_members.status_code == 200, project_members.text
    assert {member["user_id"] for member in project_members.json()} == {str(admin_id), str(employee_id)}
    with SessionLocal() as db:
        task_record = db.get(Task, UUID(task_id))
        assert task_record is not None
        task_record.assigned_to_id = employee_id
        db.commit()

    with SessionLocal() as db:
        employee = db.get(User, employee_id)
        assert employee is not None
        employee_email = employee.email
    login_employee(employee_client, employee_email)
    employee_project_update = employee_client.patch(
        f"/api/v1/projects/{project_data['id']}",
        json={"description": "Unauthorized project edit"},
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert employee_project_update.status_code == 403
    task_list = employee_client.get("/api/v1/tasks")
    assert task_list.status_code == 200
    assert [item["id"] for item in task_list.json()] == [task_id]

    updated = employee_client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"status": "in_progress", "progress": 35},
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["progress"] == "35.00"
    task_history = employee_client.get(f"/api/v1/tasks/{task_id}/history")
    assert task_history.status_code == 200, task_history.text
    status_change = next(item for item in task_history.json() if item["field_name"] == "status")
    assert status_change["old_value"] == "to_do"
    assert status_change["new_value"] == "in_progress"
    assert status_change["actor_name"] == "Unassigned Employee"
    forbidden_reassign = employee_client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"assigned_to_id": str(employee_id)},
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert forbidden_reassign.status_code == 403

    comment = employee_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"body": "Started the assigned task."},
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert comment.status_code == 201, comment.text
    task_comments = employee_client.get(f"/api/v1/tasks/{task_id}/comments")
    assert task_comments.status_code == 200
    assert task_comments.json()[0]["body"] == "Started the assigned task."
    assert task_comments.json()[0]["author_name"] == "Unassigned Employee"
    now = datetime.now(timezone.utc)
    time_log = employee_client.post(
        "/api/v1/time-logs",
        json={
            "task_id": task_id,
            "started_at": (now - timedelta(minutes=40)).isoformat(),
            "ended_at": (now - timedelta(minutes=10)).isoformat(),
            "description": "Focused implementation",
        },
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert time_log.status_code == 201, time_log.text
    assert time_log.json()["approval_status"] == "pending"
    pending_logs = admin_client.get("/api/v1/time-logs/pending")
    assert pending_logs.status_code == 200, pending_logs.text
    assert any(item["id"] == time_log.json()["id"] and item["user_name"] == "Unassigned Employee" for item in pending_logs.json())
    assert employee_client.get("/api/v1/time-logs/pending").status_code == 403
    self_review = employee_client.post(
        f"/api/v1/time-logs/{time_log.json()['id']}/decision",
        json={"decision": "approved"},
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert self_review.status_code == 403
    reject_without_reason = admin_client.post(
        f"/api/v1/time-logs/{time_log.json()['id']}/decision",
        json={"decision": "rejected"},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert reject_without_reason.status_code == 422
    decision = admin_client.post(
        f"/api/v1/time-logs/{time_log.json()['id']}/decision",
        json={"decision": "approved"},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["approval_status"] == "approved"
    assert decision.json()["approved_by_id"] == str(admin_id)
    assert decision.json()["reviewed_by_id"] == str(admin_id)
    second_time_log = employee_client.post(
        "/api/v1/time-logs",
        json={
            "task_id": task_id,
            "started_at": (now - timedelta(minutes=90)).isoformat(),
            "ended_at": (now - timedelta(minutes=60)).isoformat(),
            "description": "Secondary focused implementation",
        },
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert second_time_log.status_code == 201, second_time_log.text
    rejection = admin_client.post(
        f"/api/v1/time-logs/{second_time_log.json()['id']}/decision",
        json={"decision": "rejected", "reason": "Please correct the duration."},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert rejection.status_code == 200, rejection.text
    assert rejection.json()["approval_status"] == "rejected"
    assert rejection.json()["review_reason"] == "Please correct the duration."
    my_time_logs = employee_client.get("/api/v1/time-logs/me")
    assert my_time_logs.status_code == 200
    assert {item["id"] for item in my_time_logs.json()} >= {time_log.json()["id"], second_time_log.json()["id"]}

    report = employee_client.get(
        "/api/v1/reports/summary",
        params={
            "from_date": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat(),
            "to_date": (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat(),
        },
    )
    assert report.status_code == 200, report.text
    assert report.json()["active_projects"] == 1
    assert report.json()["open_tasks"] == 1
    assert report.json()["financial_data_configured"] is False

    export = admin_client.get(
        "/api/v1/reports/attendance.csv",
        params={
            "from_date": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat(),
            "to_date": (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat(),
        },
    )
    assert export.status_code == 200
    assert "text/csv" in export.headers["content-type"]
    assert "work_date" in export.text

    audit_response = admin_client.get("/api/v1/audit?resource_type=task")
    assert audit_response.status_code == 200
    task_audit = next(
        entry for entry in audit_response.json()
        if entry["resource_id"] == task_id and entry["action"] == "task.updated"
    )
    assert task_audit["old_values"]["status"] == "to_do"
    assert task_audit["new_values"]["status"] == "in_progress"

    outsider_email = f"outsider-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        outsider = User(
            email=outsider_email,
            display_name="Outsider",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[employee_role],
        )
        db.add(outsider)
        db.commit()
        outsider_id = outsider.id
    outsider_client = TestClient(app)
    login_employee(outsider_client, outsider_email)
    assert outsider_client.get(f"/api/v1/projects/{project_data['id']}").status_code == 404
    assert outsider_client.get("/api/v1/tasks").json() == []
    forbidden_removal = employee_client.delete(
        f"/api/v1/projects/{project_data['id']}/members/{employee_id}",
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert forbidden_removal.status_code == 403
    blocked_removal = admin_client.delete(
        f"/api/v1/projects/{project_data['id']}/members/{employee_id}",
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert blocked_removal.status_code == 409, blocked_removal.text
    removed_admin = admin_client.delete(
        f"/api/v1/projects/{project_data['id']}/members/{admin_id}",
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert removed_admin.status_code == 204, removed_admin.text
    remaining_members = admin_client.get(f"/api/v1/projects/{project_data['id']}/members")
    assert remaining_members.status_code == 200
    assert {member["user_id"] for member in remaining_members.json()} == {str(employee_id)}
    project_audit = admin_client.get(f"/api/v1/audit?resource_type=project&resource_id={project_data['id']}")
    assert project_audit.status_code == 200, project_audit.text
    assert any(entry["action"] == "project.member.removed" for entry in project_audit.json())
    with SessionLocal() as db:
        outsider = db.get(User, outsider_id)
        if outsider is not None:
            db.delete(outsider)
        db.commit()

    forbidden_archive = employee_client.post(
        f"/api/v1/projects/{project_data['id']}/archive",
        headers={"X-CSRF-Token": csrf(employee_client)},
    )
    assert forbidden_archive.status_code == 403
    archived = admin_client.post(
        f"/api/v1/projects/{project_data['id']}/archive",
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert project_data["id"] not in {item["id"] for item in admin_client.get("/api/v1/projects").json()}
    assert admin_client.get(f"/api/v1/projects/{project_data['id']}").status_code == 404
    with SessionLocal() as db:
        archived_project = db.get(Project, UUID(project_data["id"]))
        assert archived_project is not None
        assert archived_project.archived_at is not None
    archive_audit = admin_client.get(f"/api/v1/audit?resource_type=project&resource_id={project_data['id']}")
    assert archive_audit.status_code == 200, archive_audit.text
    assert any(entry["action"] == "project.archived" for entry in archive_audit.json())


def test_team_lead_time_log_reviews_are_team_scoped() -> None:
    suffix = uuid4().hex
    lead_email = f"review-lead-{suffix}@example.com"
    member_email = f"review-member-{suffix}@example.com"
    outsider_email = f"review-outsider-{suffix}@example.com"
    user_ids: list[UUID] = []
    log_ids: list[UUID] = []
    team_id: UUID | None = None
    department_id: UUID | None = None

    with SessionLocal() as db:
        lead_role = db.scalar(select(Role).where(Role.key == "team_lead"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert lead_role is not None and employee_role is not None
        lead = User(email=lead_email, display_name="Review Lead", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[lead_role])
        member = User(email=member_email, display_name="Scoped Member", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[employee_role])
        outsider = User(email=outsider_email, display_name="Outside Member", password_hash=password_hash.hash("Correct-Horse-42!"), roles=[employee_role])
        department = Department(name=f"Review Department {suffix}", code=f"REV-{suffix[:8]}")
        db.add_all([lead, member, outsider, department])
        db.flush()
        team = Team(name=f"Review Team {suffix}", department_id=department.id)
        db.add(team)
        db.flush()
        db.execute(team_members.insert().values(team_id=team.id, user_id=lead.id))
        db.execute(team_members.insert().values(team_id=team.id, user_id=member.id))
        now = datetime.now(timezone.utc)
        scoped_log = TimeLog(
            user_id=member.id,
            started_at=now - timedelta(minutes=30),
            ended_at=now - timedelta(minutes=20),
            approval_status="pending",
        )
        outside_log = TimeLog(
            user_id=outsider.id,
            started_at=now - timedelta(minutes=60),
            ended_at=now - timedelta(minutes=50),
            approval_status="pending",
        )
        db.add_all([scoped_log, outside_log])
        db.commit()
        user_ids = [lead.id, member.id, outsider.id]
        log_ids = [scoped_log.id, outside_log.id]
        team_id = team.id
        department_id = department.id

    client = TestClient(app)
    try:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": lead_email, "password": "Correct-Horse-42!", "selected_role": "team_lead"},
            headers={"X-CSRF-Token": csrf(client)},
        )
        assert login.status_code == 200, login.text
        pending = client.get("/api/v1/time-logs/pending")
        assert pending.status_code == 200, pending.text
        assert {item["id"] for item in pending.json()} == {str(log_ids[0])}
        outside_review = client.post(
            f"/api/v1/time-logs/{log_ids[1]}/decision",
            json={"decision": "approved"},
            headers={"X-CSRF-Token": csrf(client)},
        )
        assert outside_review.status_code == 403
        approved = client.post(
            f"/api/v1/time-logs/{log_ids[0]}/decision",
            json={"decision": "approved"},
            headers={"X-CSRF-Token": csrf(client)},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["reviewed_by_id"] == str(user_ids[0])
    finally:
        with SessionLocal() as db:
            db.query(TimeLog).filter(TimeLog.id.in_(log_ids)).delete(synchronize_session=False)
            db.query(AuthSession).filter(AuthSession.user_id.in_(user_ids)).delete(synchronize_session=False)
            db.execute(team_members.delete().where(team_members.c.team_id == team_id))
            db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
            team = db.get(Team, team_id)
            if team is not None:
                db.delete(team)
                db.flush()
            department = db.get(Department, department_id)
            if department is not None:
                db.delete(department)
            db.commit()


def test_project_closure_requires_admin_approval(project_clients) -> None:
    admin_client, _, admin_id, _ = project_clients
    lead_email = f"closure-lead-{uuid4().hex}@example.com"
    lead_id: UUID | None = None
    project_id: UUID | None = None
    approval_id: UUID | None = None
    team_id: UUID | None = None
    department_id: UUID | None = None

    with SessionLocal() as db:
        admin = db.get(User, admin_id)
        lead_role = db.scalar(select(Role).where(Role.key == "team_lead"))
        assert admin is not None and lead_role is not None
        admin_email = admin.email
        lead = User(
            email=lead_email,
            display_name="Closure Lead",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[lead_role],
        )
        department = Department(name=f"Closure Department {uuid4().hex[:8]}", code=f"CLS-{uuid4().hex[:8]}")
        db.add_all([lead, department])
        db.flush()
        team = Team(name=f"Closure Team {uuid4().hex[:8]}", department_id=department.id)
        db.add(team)
        db.flush()
        db.execute(team_members.insert().values(team_id=team.id, user_id=lead.id))
        db.commit()
        lead_id = lead.id
        team_id = team.id
        department_id = department.id

    admin_login = admin_client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert admin_login.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, admin_id)
        assert setting is not None and setting.secret_ciphertext is not None
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    verified = admin_client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": csrf(admin_client)},
    )
    assert verified.status_code == 200

    try:
        project = admin_client.post(
            "/api/v1/projects",
            json={"name": f"Test project {uuid4().hex[:8]}", "team_id": str(team_id)},
            headers={"X-CSRF-Token": csrf(admin_client)},
        )
        assert project.status_code == 201, project.text
        project_id = UUID(project.json()["id"])

        lead_client = TestClient(app)
        lead_login = lead_client.post(
            "/api/v1/auth/login",
            json={"email": lead_email, "password": "Correct-Horse-42!", "selected_role": "team_lead"},
            headers={"X-CSRF-Token": csrf(lead_client)},
        )
        assert lead_login.status_code == 200, lead_login.text
        request_payload = {"reason": "Project scope is complete and no further work is planned."}
        closure = lead_client.post(
            f"/api/v1/projects/{project_id}/closure-request",
            json=request_payload,
            headers={"X-CSRF-Token": csrf(lead_client)},
        )
        assert closure.status_code == 201, closure.text
        approval_id = UUID(closure.json()["id"])
        assert closure.json()["status"] == "pending"
        assert closure.json()["scope_type"] == "team"
        duplicate = lead_client.post(
            f"/api/v1/projects/{project_id}/closure-request",
            json=request_payload,
            headers={"X-CSRF-Token": csrf(lead_client)},
        )
        assert duplicate.status_code == 409
        spoofed = lead_client.post(
            "/api/v1/approvals",
            json={
                "request_type": "project_closure",
                "resource_type": "project",
                "resource_id": str(project_id),
                "scope_type": "team",
                "scope_id": str(team_id),
                "payload": {},
                "approver_ids": [str(admin_id)],
            },
            headers={"X-CSRF-Token": csrf(lead_client)},
        )
        assert spoofed.status_code == 422
        lead_approvals = lead_client.get("/api/v1/approvals")
        assert lead_approvals.status_code == 200
        assert next(item for item in lead_approvals.json() if item["id"] == str(approval_id))["can_decide"] is False
        admin_approvals = admin_client.get("/api/v1/approvals")
        assert admin_approvals.status_code == 200
        assert next(item for item in admin_approvals.json() if item["id"] == str(approval_id))["can_decide"] is True
        decision = admin_client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            json={"decision": "approved", "reason": "Closure approved."},
            headers={"X-CSRF-Token": csrf(admin_client)},
        )
        assert decision.status_code == 200, decision.text
        assert decision.json()["status"] == "approved"
        assert admin_client.get(f"/api/v1/projects/{project_id}").status_code == 404
        with SessionLocal() as db:
            archived = db.get(Project, project_id)
            assert archived is not None and archived.status == "archived" and archived.archived_at is not None
    finally:
        if approval_id is not None or project_id is not None or lead_id is not None:
            with SessionLocal() as db:
                if approval_id is not None:
                    db.query(Notification).filter(Notification.resource_id == approval_id).delete(synchronize_session=False)
                    db.query(ApprovalStep).filter(ApprovalStep.approval_request_id == approval_id).delete(synchronize_session=False)
                    db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).delete(synchronize_session=False)
                if project_id is not None:
                    db.query(ProjectMembership).filter(ProjectMembership.project_id == project_id).delete(synchronize_session=False)
                    project_record = db.get(Project, project_id)
                    if project_record is not None:
                        db.delete(project_record)
                if lead_id is not None:
                    db.query(AuthSession).filter(AuthSession.user_id == lead_id).delete(synchronize_session=False)
                    db.execute(team_members.delete().where(team_members.c.user_id == lead_id))
                    lead = db.get(User, lead_id)
                    if lead is not None:
                        db.delete(lead)
                if team_id is not None:
                    team = db.get(Team, team_id)
                    if team is not None:
                        db.delete(team)
                        db.flush()
                if department_id is not None:
                    department = db.get(Department, department_id)
                    if department is not None:
                        db.delete(department)
                db.commit()
