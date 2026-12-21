from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app import main


client = TestClient(main.app)


def test_health_reports_database_connection(monkeypatch) -> None:
    monkeypatch.setattr(main, "check_database", lambda: None)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_health_hides_database_error_details(monkeypatch) -> None:
    def fail_connection() -> None:
        raise SQLAlchemyError("private connection detail")

    monkeypatch.setattr(main, "check_database", fail_connection)

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {
        "detail": {"status": "degraded", "database": "unavailable"}
    }
    assert "private connection detail" not in response.text