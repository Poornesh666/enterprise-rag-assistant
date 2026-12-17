from datetime import datetime, timedelta, timezone
import re

from fastapi import HTTPException
from fastapi.testclient import TestClient
from jose import jwt
from langchain_core.documents import Document

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.users import User
import app.rag.graph as graph_module
from tests.conftest import TestingSessionLocal


CSRF_INPUT_RE = re.compile(
    r'name=["\']csrf_token["\']\s+value=["\']([^"\']+)["\']'
)


def extract_csrf_token(html: str) -> str:
    match = CSRF_INPUT_RE.search(html)
    assert match is not None, "Expected csrf_token hidden input in HTML."
    return match.group(1)


def login_via_web(client: TestClient, username: str, password: str) -> str:
    """Perform a full browser-style CSRF + form login and return chat CSRF token."""
    login_page = client.get("/ui/login")
    assert login_page.status_code == 200
    csrf_token = extract_csrf_token(login_page.text)

    resp = client.post(
        "/ui/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Redirect") == "/ui/chat"

    chat_page = client.get("/ui/chat")
    assert chat_page.status_code == 200
    return extract_csrf_token(chat_page.text)


def test_root_redirects_unauthenticated_to_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/login"


def test_login_and_register_pages_render_and_static_assets_served(client):
    login_resp = client.get("/ui/login")
    assert login_resp.status_code == 200
    assert "Enterprise RAG Assistant" in login_resp.text
    assert 'name="csrf_token"' in login_resp.text
    assert "/static/js/htmx.min.js" in login_resp.text
    assert "/static/js/app.js" in login_resp.text
    assert "/static/css/style.css" in login_resp.text

    register_resp = client.get("/ui/register")
    assert register_resp.status_code == 200
    assert "Create Employee Account" in register_resp.text
    assert 'name="confirm_password"' in register_resp.text

    for asset in (
        "/static/js/htmx.min.js",
        "/static/js/app.js",
        "/static/css/style.css",
        "/static/favicon.svg",
    ):
        asset_resp = client.get(asset)
        assert asset_resp.status_code == 200


def test_browser_login_success_sets_secure_cookie_attributes(client, monkeypatch):
    monkeypatch.setattr(settings, "cookie_secure", False)

    login_page = client.get("/ui/login")
    csrf_token = extract_csrf_token(login_page.text)

    response = client.post(
        "/ui/login",
        data={
            "username": "Tony",
            "password": "password123",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert response.headers.get("HX-Redirect") == "/ui/chat"

    set_cookie_headers = response.headers.get_list("set-cookie")
    auth_header = next(
        h for h in set_cookie_headers if h.startswith(f"{settings.auth_cookie_name}=")
    )
    assert "HttpOnly" in auth_header
    assert "SameSite=lax" in auth_header
    assert f"Max-Age={settings.access_token_expire_minutes * 60}" in auth_header
    assert "Path=/" in auth_header
    assert "Secure" not in auth_header

    # JWT must never be exposed in HTML templates.
    chat_resp = client.get("/ui/chat")
    assert chat_resp.status_code == 200
    cookie_jwt = client.cookies.get(settings.auth_cookie_name)
    assert cookie_jwt is not None
    assert cookie_jwt not in chat_resp.text
    assert "no-store" in chat_resp.headers.get("cache-control", "")


def test_cookie_secure_enabled_in_production(client, monkeypatch):
    monkeypatch.setattr(settings, "cookie_secure", None)
    monkeypatch.setattr(settings, "environment", "production")

    with TestClient(app, base_url="https://testserver") as https_client:
        login_page = https_client.get("/ui/login")
        csrf_token = extract_csrf_token(login_page.text)

        response = https_client.post(
            "/ui/login",
            data={
                "username": "Tony",
                "password": "password123",
                "csrf_token": csrf_token,
            },
            headers={"HX-Request": "true"},
        )
        assert response.status_code == 200
        set_cookie_headers = response.headers.get_list("set-cookie")
        auth_header = next(
            h for h in set_cookie_headers if h.startswith(f"{settings.auth_cookie_name}=")
        )
        assert "Secure" in auth_header


def test_invalid_login_credentials_rejected(client):
    login_page = client.get("/ui/login")
    csrf_token = extract_csrf_token(login_page.text)

    response = client.post(
        "/ui/login",
        data={
            "username": "Tony",
            "password": "wrong-password",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 401
    assert "Invalid username or password." in response.text
    assert client.cookies.get(settings.auth_cookie_name) is None


def test_unauthenticated_access_to_protected_pages_rejected(client):
    chat_get = client.get("/ui/chat", follow_redirects=False)
    assert chat_get.status_code == 303
    assert chat_get.headers["location"] == "/ui/login"

    chat_post = client.post(
        "/ui/chat",
        data={"message": "Hello"},
        headers={"HX-Request": "true"},
    )
    assert chat_post.status_code == 401
    assert chat_post.headers.get("HX-Redirect") == "/ui/login"

    clear_post = client.post(
        "/ui/chat/clear",
        headers={"HX-Request": "true"},
    )
    assert clear_post.status_code == 401


def test_expired_and_invalid_jwt_rejected(client):
    # Invalid JWT string
    client.cookies.set(settings.auth_cookie_name, "not-a-valid-jwt")
    resp = client.get("/ui/chat", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/ui/login?expired=1"

    # Expired JWT signed with real secret
    expired_payload = {
        "sub": "Tony",
        "role": "engineering",
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }
    expired_jwt = jwt.encode(
        expired_payload,
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    client.cookies.set(settings.auth_cookie_name, expired_jwt)

    post_resp = client.post(
        "/ui/chat",
        data={"message": "What is our deployment process?"},
        headers={"HX-Request": "true"},
    )
    assert post_resp.status_code == 401
    assert post_resp.headers.get("HX-Redirect") == "/ui/login?expired=1"


def test_public_registration_cannot_assign_privileged_roles(client):
    reg_page = client.get("/ui/register")
    csrf_token = extract_csrf_token(reg_page.text)

    response = client.post(
        "/ui/register",
        data={
            "username": "new_employee",
            "password": "securepassword123",
            "confirm_password": "securepassword123",
            "role": "c-levelexecutives",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    assert response.headers.get("HX-Redirect") == "/ui/login?registered=1"

    db = TestingSessionLocal()
    try:
        user = db.query(User).filter(User.username == "new_employee").first()
        assert user is not None
        assert user.role == "employee"
    finally:
        db.close()

    # Password mismatch validation
    reg_page_2 = client.get("/ui/register")
    csrf_2 = extract_csrf_token(reg_page_2.text)
    bad_resp = client.post(
        "/ui/register",
        data={
            "username": "mismatch_user",
            "password": "securepassword123",
            "confirm_password": "differentpassword",
            "csrf_token": csrf_2,
        },
        headers={"HX-Request": "true"},
    )
    assert bad_resp.status_code == 400
    assert "Passwords do not match." in bad_resp.text


def test_authenticated_chat_uses_actual_db_role_and_renders_html(client, monkeypatch):
    captured_roles = []

    def fake_retrieve(query: str, role: str):
        captured_roles.append(role)
        return [
            Document(
                page_content="Engineering deployment policy.",
                metadata={"role": "engineering", "source": "engineering_master_doc.md"},
            )
        ]

    monkeypatch.setattr(graph_module, "retrieve_documents", fake_retrieve)
    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Follow the standard CI/CD deployment pipeline.",
    )

    csrf_token = login_via_web(client, "Tony", "password123")

    # Even if a client sends a forged role field or header, DB role ('engineering') wins.
    resp = client.post(
        "/ui/chat",
        data={
            "message": "What is our deployment pipeline?",
            "role": "c-levelexecutives",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true", "X-User-Role": "finance"},
    )

    assert resp.status_code == 200
    assert captured_roles == ["engineering"]
    assert "What is our deployment pipeline?" in resp.text
    assert "Follow the standard CI/CD deployment pipeline." in resp.text
    assert "Role scope: engineering" in resp.text
    assert "Latency:" in resp.text
    assert 'id="welcome-screen" hx-swap-oob="delete"' in resp.text

    # Verify DB role change takes effect even with an existing JWT cookie.
    db = TestingSessionLocal()
    try:
        tony = db.query(User).filter(User.username == "Tony").first()
        tony.role = "finance"
        db.commit()
    finally:
        db.close()

    resp_after_role_change = client.post(
        "/ui/chat",
        data={
            "message": "Show Q4 summary",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )
    assert resp_after_role_change.status_code == 200
    assert captured_roles == ["engineering", "finance"]


def test_empty_chat_input_validation(client, monkeypatch):
    rag_called = []
    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: rag_called.append(query) or [],
    )

    csrf_token = login_via_web(client, "Tony", "password123")

    resp = client.post(
        "/ui/chat",
        data={"message": "   \n  ", "csrf_token": csrf_token},
        headers={"HX-Request": "true"},
    )

    assert resp.status_code == 400
    assert "Please enter a question before sending." in resp.text
    assert resp.headers.get("HX-Retarget") == "#chat-error"
    assert len(rag_called) == 0


def test_no_documents_retrieval_skips_llm_gracefully(client, monkeypatch):
    llm_calls = []
    monkeypatch.setattr(graph_module, "retrieve_documents", lambda query, role: [])
    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: llm_calls.append(prompt) or "unused",
    )

    csrf_token = login_via_web(client, "Tony", "password123")

    resp = client.post(
        "/ui/chat",
        data={
            "message": "Show me confidential executive salaries",
            "csrf_token": csrf_token,
        },
        headers={"HX-Request": "true"},
    )

    assert resp.status_code == 200
    assert len(llm_calls) == 0
    assert "No authorized documents matched your question" in resp.text


def test_llm_service_failure_handled_without_leaking_details(client, monkeypatch):
    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [Document(page_content="Doc", metadata={"role": role})],
    )

    def failing_llm(prompt: str) -> str:
        raise HTTPException(
            status_code=503,
            detail="Groq service unavailable: internal_api_key_xyz Traceback",
        )

    monkeypatch.setattr(graph_module, "generate_response", failing_llm)

    csrf_token = login_via_web(client, "Tony", "password123")

    resp = client.post(
        "/ui/chat",
        data={"message": "Summarize engineering docs", "csrf_token": csrf_token},
        headers={"HX-Request": "true"},
    )

    assert resp.status_code == 503
    assert "temporarily unavailable" in resp.text
    assert "internal_api_key_xyz" not in resp.text
    assert "Traceback" not in resp.text


def test_logout_clears_auth_cookie_and_blocks_subsequent_chat(client):
    csrf_token = login_via_web(client, "Tony", "password123")

    logout_resp = client.post(
        "/ui/logout",
        data={"csrf_token": csrf_token},
        headers={"HX-Request": "true"},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.headers.get("HX-Redirect") == "/ui/login"

    chat_after_logout = client.get("/ui/chat", follow_redirects=False)
    assert chat_after_logout.status_code == 303
    assert chat_after_logout.headers["location"] == "/ui/login"


def test_csrf_protection_enforced_across_all_state_changing_routes(client):
    # 1. Login without CSRF
    client.get("/ui/login")
    login_no_csrf = client.post(
        "/ui/login",
        data={"username": "Tony", "password": "password123"},
        headers={"HX-Request": "true"},
    )
    assert login_no_csrf.status_code == 403

    # 2. Register with forged CSRF
    client.get("/ui/register")
    register_bad_csrf = client.post(
        "/ui/register",
        data={
            "username": "csrf_victim",
            "password": "password123",
            "confirm_password": "password123",
            "csrf_token": "forged-token.invalid",
        },
        headers={"HX-Request": "true"},
    )
    assert register_bad_csrf.status_code == 403

    # 3. Authenticated chat, clear, and logout without valid CSRF
    login_via_web(client, "Tony", "password123")

    chat_bad_csrf = client.post(
        "/ui/chat",
        data={"message": "Hello", "csrf_token": "wrong-csrf"},
        headers={"HX-Request": "true"},
    )
    assert chat_bad_csrf.status_code == 403

    clear_bad_csrf = client.post(
        "/ui/chat/clear",
        data={"csrf_token": "wrong-csrf"},
        headers={"HX-Request": "true"},
    )
    assert clear_bad_csrf.status_code == 403

    logout_bad_csrf = client.post(
        "/ui/logout",
        data={"csrf_token": "wrong-csrf"},
        headers={"HX-Request": "true"},
    )
    assert logout_bad_csrf.status_code == 403


def test_html_escaping_of_user_input_and_llm_output(client, monkeypatch):
    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [Document(page_content="Safe doc", metadata={"role": role})],
    )
    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: '<img src=x onerror="alert(2)"> & <b>bold</b>',
    )

    csrf_token = login_via_web(client, "Tony", "password123")
    malicious_input = '<script>alert("xss")</script>'

    resp = client.post(
        "/ui/chat",
        data={"message": malicious_input, "csrf_token": csrf_token},
        headers={"HX-Request": "true"},
    )

    assert resp.status_code == 200
    assert "<script>alert" not in resp.text
    assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in resp.text
    assert '<img src=x onerror="alert(2)">' not in resp.text
    assert "&lt;img src=x onerror=&#34;alert(2)&#34;&gt;" in resp.text


def test_user_isolation_and_clear_chat(client, monkeypatch):
    # Create a second user with employee role.
    db = TestingSessionLocal()
    try:
        db.add(
            User(
                username="Bob",
                password=hash_password("employeepass"),
                role="employee",
            )
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [
            Document(page_content=f"Doc for {role}", metadata={"role": role})
        ],
    )
    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Answer scoped to user role.",
    )

    with TestClient(app) as client_tony, TestClient(app) as client_bob:
        tony_csrf = login_via_web(client_tony, "Tony", "password123")
        bob_csrf = login_via_web(client_bob, "Bob", "employeepass")

        tony_chat = client_tony.get("/ui/chat")
        bob_chat = client_bob.get("/ui/chat")

        assert "Tony" in tony_chat.text
        assert "engineering" in tony_chat.text
        assert "Bob" not in tony_chat.text

        assert "Bob" in bob_chat.text
        assert "employee" in bob_chat.text
        assert "Tony" not in bob_chat.text

        bob_resp = client_bob.post(
            "/ui/chat",
            data={"message": "Leave policy?", "csrf_token": bob_csrf},
            headers={"HX-Request": "true"},
        )
        assert bob_resp.status_code == 200
        assert "Role scope: employee" in bob_resp.text

        clear_resp = client_tony.post(
            "/ui/chat/clear",
            data={"csrf_token": tony_csrf},
            headers={"HX-Request": "true"},
        )
        assert clear_resp.status_code == 200
        assert "Welcome, Tony" in clear_resp.text
        assert "Bob" not in clear_resp.text


def test_deleted_user_session_is_invalidated(client):
    token = create_access_token({"sub": "GhostUser", "role": "engineering"})
    client.cookies.set(settings.auth_cookie_name, token)

    resp = client.get("/ui/chat", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/ui/login?expired=1"
