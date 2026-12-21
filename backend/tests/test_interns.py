from collections.abc import Iterator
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
from app.models.identity import MfaSetting, Role, User
from app.models.interns import Intern, InternCertificate, InternEvaluation, InternMentor


@pytest.fixture
def intern_clients(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, TestClient, UUID, UUID]]:
    monkeypatch.setattr(settings, "auth_secret_key", SecretStr("test-auth-secret-" + "x" * 48))
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode("ascii")))
    admin_email = f"admin-{uuid4().hex}@example.com"
    mentor_email = f"mentor-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        admin_role = db.scalar(select(Role).where(Role.key == "admin"))
        employee_role = db.scalar(select(Role).where(Role.key == "employee"))
        assert admin_role is not None and employee_role is not None
        admin = User(
            email=admin_email,
            display_name="Intern Admin",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[admin_role],
        )
        mentor = User(
            email=mentor_email,
            display_name="Intern Mentor",
            password_hash=password_hash.hash("Correct-Horse-42!"),
            roles=[employee_role],
        )
        db.add_all([admin, mentor])
        db.commit()
        admin_id = admin.id
        mentor_id = mentor.id

    yield TestClient(app), TestClient(app), admin_id, mentor_id

    with SessionLocal() as db:
        intern_ids = list(db.scalars(select(Intern.user_id).where(Intern.intern_code.like("TEST-INT-%"))).all())
        if intern_ids:
            db.query(InternCertificate).filter(InternCertificate.intern_id.in_(intern_ids)).delete(synchronize_session=False)
            db.query(InternEvaluation).filter(InternEvaluation.intern_id.in_(intern_ids)).delete(synchronize_session=False)
            db.query(InternMentor).filter(InternMentor.intern_id.in_(intern_ids)).delete(synchronize_session=False)
            db.query(Intern).filter(Intern.user_id.in_(intern_ids)).delete(synchronize_session=False)
            db.query(User).filter(User.id.in_(intern_ids)).delete(synchronize_session=False)
        for user_id in (admin_id, mentor_id):
            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)
        db.commit()


def _csrf(client: TestClient) -> str:
    return client.get("/api/v1/auth/csrf").json()["csrf_token"]


def _login_employee(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Correct-Horse-42!", "selected_role": "employee"},
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert response.status_code == 200


def test_intern_mentor_scope_and_admin_stipend_privacy(intern_clients) -> None:
    admin_client, mentor_client, admin_id, mentor_id = intern_clients
    with SessionLocal() as db:
        admin = db.get(User, admin_id)
        mentor = db.get(User, mentor_id)
        assert admin and mentor
        admin_email = admin.email
        mentor_email = mentor.email

    challenge = admin_client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "Correct-Horse-42!", "selected_role": "admin"},
        headers={"X-CSRF-Token": _csrf(admin_client)},
    )
    assert challenge.status_code == 200
    with SessionLocal() as db:
        setting = db.get(MfaSetting, admin_id)
        assert setting and setting.secret_ciphertext
        code = pyotp.TOTP(decrypt_totp_secret(setting.secret_ciphertext)).now()
    assert admin_client.post(
        "/api/v1/auth/mfa/verify",
        json={"code": code},
        headers={"X-CSRF-Token": _csrf(admin_client)},
    ).status_code == 200

    created = admin_client.post(
        "/api/v1/interns",
        json={
            "email": f"intern-{uuid4().hex}@example.com",
            "display_name": "Project Intern",
            "password": "Strong-Intern-42!",
            "intern_code": f"TEST-INT-{uuid4().hex[:8].upper()}",
            "start_date": "2026-01-01",
            "end_date": "2026-12-01",
            "mentor_id": str(mentor_id),
            "stipend": "1200.00",
        },
        headers={"X-CSRF-Token": _csrf(admin_client)},
    )
    assert created.status_code == 201, created.text
    assert created.json()["stipend"] == "1200.00"
    intern_id = created.json()["id"]

    _login_employee(mentor_client, mentor_email)
    visible = mentor_client.get("/api/v1/interns")
    assert visible.status_code == 200
    mentor_entry = next(item for item in visible.json() if item["id"] == intern_id)
    assert "stipend" not in mentor_entry
    assert mentor_client.get(f"/api/v1/interns/{intern_id}").status_code == 200

    evaluation = mentor_client.post(
        f"/api/v1/interns/{intern_id}/evaluations",
        json={"rating": 5, "feedback": "Reliable delivery and clear communication."},
        headers={"X-CSRF-Token": _csrf(mentor_client)},
    )
    assert evaluation.status_code == 201, evaluation.text
    assert mentor_client.patch(
        f"/api/v1/interns/{intern_id}/status",
        json={"status": "completed"},
        headers={"X-CSRF-Token": _csrf(mentor_client)},
    ).status_code == 403

    completed = admin_client.patch(
        f"/api/v1/interns/{intern_id}/status",
        json={"status": "completed"},
        headers={"X-CSRF-Token": _csrf(admin_client)},
    )
    assert completed.status_code == 200
    certificate = admin_client.post(
        f"/api/v1/interns/{intern_id}/certificate",
        headers={"X-CSRF-Token": _csrf(admin_client)},
    )
    assert certificate.status_code == 201, certificate.text
    assert certificate.json()["certificate_code"].startswith("DV-")