from fastapi import HTTPException
from langchain_core.documents import Document
import pytest

from app.core.config import settings
from app.core.rate_limit import login_rate_limiter
from app.core.security import create_access_token
import app.db.seed_db as seed_db_module
from app.models.users import User
import app.rag.graph as graph_module
import app.rag.llm as llm_module
import app.rag.vectorstore as vectorstore_module
import app.services.chat_service as chat_service_module
from tests.conftest import TestingSessionLocal


def test_health_endpoint_reports_healthy_with_populated_index(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["chunks"] > 0


def test_wildcard_cors_is_not_enabled_by_default(client):
    resp = client.get(
        "/health",
        headers={"Origin": "https://evil.example.com"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") != "*"


def test_rest_chat_resolves_live_database_role_and_rejects_deleted_user(
    client,
    monkeypatch,
):
    captured_roles = []
    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: captured_roles.append(role)
        or [Document(page_content="Finance doc", metadata={"role": role})],
    )
    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Scoped answer.",
    )

    # Issue a JWT while Tony has 'engineering' role, then promote/change DB role.
    token = create_access_token({"sub": "Tony", "role": "engineering"})
    headers = {"Authorization": f"Bearer {token}"}

    db = TestingSessionLocal()
    try:
        tony = db.query(User).filter(User.username == "Tony").first()
        tony.role = "finance"
        db.commit()
    finally:
        db.close()

    resp = client.post(
        "/chat",
        headers=headers,
        json={"message": "What is our revenue?"},
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "finance"
    assert captured_roles == ["finance"]

    # Deleting user invalidates existing JWT for REST too.
    db = TestingSessionLocal()
    try:
        tony = db.query(User).filter(User.username == "Tony").first()
        db.delete(tony)
        db.commit()
    finally:
        db.close()

    deleted_resp = client.post(
        "/chat",
        headers=headers,
        json={"message": "Still allowed?"},
    )
    assert deleted_resp.status_code == 401


def test_llm_error_is_sanitized_in_rest_response(client, auth_headers, monkeypatch):
    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [Document(page_content="Doc", metadata={"role": role})],
    )

    def boom(**kwargs):
        raise RuntimeError("secret-provider-key-leaked-in-exception")

    monkeypatch.setattr(llm_module.client.chat.completions, "create", boom)

    resp = client.post(
        "/chat",
        headers=auth_headers,
        json={"message": "Explain deployment policy"},
    )
    assert resp.status_code == 503
    assert "secret-provider-key" not in resp.text
    assert resp.json()["detail"] == "AI generation service is temporarily unavailable."


def test_login_rate_limiting_returns_429(client, monkeypatch):
    monkeypatch.setattr(login_rate_limiter, "max_requests", 2)

    for _ in range(2):
        r = client.post(
            "/login",
            data={"username": "Tony", "password": "wrong"},
        )
        assert r.status_code == 401

    blocked = client.post(
        "/login",
        data={"username": "Tony", "password": "wrong"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_rag_concurrency_limit_returns_503_when_saturated(
    client,
    auth_headers,
    monkeypatch,
):
    class SaturatedSemaphore:
        def acquire(self, timeout=None):
            return False

        def release(self):
            pass

    monkeypatch.setattr(
        chat_service_module,
        "_rag_semaphore",
        SaturatedSemaphore(),
    )

    resp = client.post(
        "/chat",
        headers=auth_headers,
        json={"message": "Hello"},
    )
    assert resp.status_code == 503
    assert "maximum concurrent requests" in resp.json()["detail"]


def test_seed_db_skips_when_unconfigured_and_is_idempotent(client, monkeypatch):
    monkeypatch.setattr(seed_db_module, "SessionLocal", TestingSessionLocal)
    for var in (
        "SEED_DEMO_USERS",
        "DEMO_EMPLOYEE_PASSWORD",
        "DEMO_ENGINEERING_PASSWORD",
        "DEMO_FINANCE_PASSWORD",
        "DEMO_HR_PASSWORD",
        "DEMO_MARKETING_PASSWORD",
        "DEMO_EXECUTIVE_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)

    assert seed_db_module.seed_users() == 0

    monkeypatch.setenv("DEMO_EMPLOYEE_USERNAME", "DemoEmp")
    monkeypatch.setenv("DEMO_EMPLOYEE_PASSWORD", "test-demo-pass-123")
    assert seed_db_module.seed_users() == 1
    assert seed_db_module.seed_users() == 0


def test_verify_vectorstore_ready_refuses_missing_index(monkeypatch, tmp_path):
    missing_dir = tmp_path / "missing_chroma"
    monkeypatch.setattr(settings, "chroma_db_path", str(missing_dir))

    with pytest.raises(RuntimeError, match="missing or incomplete"):
        vectorstore_module.verify_vectorstore_ready()
    assert not missing_dir.exists()
