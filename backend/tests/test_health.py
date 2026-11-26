"""Tests for the FastAPI health-check endpoints."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_v1_health_check_works_without_supabase() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Priview API"
    assert payload["database"] in {"unconfigured", "connected", "error"}
    assert isinstance(payload["supabase_configured"], bool)


def test_root_health_check_works() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
