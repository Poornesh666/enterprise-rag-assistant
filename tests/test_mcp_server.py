
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from mcp.server.mcpserver.tools.base import ToolError

from app.mcp_server import server


def make_context(headers=None):
    """Create a lightweight mock MCP request context."""
    return SimpleNamespace(headers=headers or {})


def test_authenticate_request_with_missing_authorization_header():
    ctx = make_context()

    with pytest.raises(ToolError, match="Missing or invalid"):
        server.authenticate_request(ctx)


def test_authenticate_request_with_invalid_bearer_scheme():
    ctx = make_context({
        "authorization": "Basic some-token"
    })

    with pytest.raises(ToolError, match="Missing or invalid"):
        server.authenticate_request(ctx)


def test_authenticate_request_with_empty_bearer_token():
    ctx = make_context({
        "authorization": "Bearer "
    })

    with pytest.raises(ToolError, match="Missing access token"):
        server.authenticate_request(ctx)


def test_authenticate_request_with_invalid_jwt(monkeypatch):
    monkeypatch.setattr(
        server,
        "verify_access_token",
        lambda token: None,
    )

    ctx = make_context({
        "authorization": "Bearer invalid-token"
    })

    with pytest.raises(ToolError, match="Invalid or expired"):
        server.authenticate_request(ctx)


def test_authenticate_request_with_deleted_user(monkeypatch):
    monkeypatch.setattr(
        server,
        "verify_access_token",
        lambda token: {
            "username": "deleted_user",
            "role": "engineering",
        },
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None

    monkeypatch.setattr(
        server,
        "SessionLocal",
        lambda: mock_db,
    )

    ctx = make_context({
        "authorization": "Bearer valid-looking-token"
    })

    with pytest.raises(ToolError, match="does not exist"):
        server.authenticate_request(ctx)

    mock_db.close.assert_called_once()


def test_authenticate_request_uses_current_database_role(monkeypatch):
    monkeypatch.setattr(
        server,
        "verify_access_token",
        lambda token: {
            "username": "Tony",
            "role": "finance",
        },
    )

    mock_user = SimpleNamespace(
        username="Tony",
        role="engineering",
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = mock_user

    monkeypatch.setattr(
        server,
        "SessionLocal",
        lambda: mock_db,
    )

    ctx = make_context({
        "authorization": "Bearer valid-looking-token"
    })

    role = server.authenticate_request(ctx)

    assert role == "engineering"
    mock_db.close.assert_called_once()


def test_authenticate_request_accepts_case_insensitive_header_name(
    monkeypatch,
):
    monkeypatch.setattr(
        server,
        "verify_access_token",
        lambda token: {
            "username": "Tony",
            "role": "engineering",
        },
    )

    mock_user = SimpleNamespace(
        username="Tony",
        role="engineering",
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = mock_user

    monkeypatch.setattr(
        server,
        "SessionLocal",
        lambda: mock_db,
    )

    ctx = make_context({
        "Authorization": "Bearer valid-looking-token"
    })

    assert server.authenticate_request(ctx) == "engineering"
    mock_db.close.assert_called_once()


def test_search_rejects_empty_query():
    ctx = make_context()

    with pytest.raises(ToolError, match="Search query cannot be empty"):
        server.search_internal_documents("", ctx)


def test_search_rejects_whitespace_query():
    ctx = make_context()

    with pytest.raises(ToolError, match="Search query cannot be empty"):
        server.search_internal_documents("   ", ctx)



from langchain_core.documents import Document


def test_search_uses_authenticated_role_and_returns_documents(monkeypatch):
    mock_documents = [
        Document(
            page_content="Production deployments require manual approval.",
            metadata={"source": "engineering_master_doc.md"},
        )
    ]

    monkeypatch.setattr(
        server,
        "authenticate_request",
        lambda ctx: "engineering",
    )

    retrieval_calls = []

    def mock_retrieve_documents(query, role):
        retrieval_calls.append({
            "query": query,
            "role": role,
        })
        return mock_documents

    monkeypatch.setattr(
        server,
        "retrieve_documents",
        mock_retrieve_documents,
    )

    ctx = make_context()

    result = server.search_internal_documents(
        "  deployment policy  ",
        ctx,
    )

    assert retrieval_calls == [{
        "query": "deployment policy",
        "role": "engineering",
    }]

    assert "Production deployments require manual approval." in result
    assert "engineering_master_doc.md" in result


def test_search_returns_message_when_no_documents_found(monkeypatch):
    monkeypatch.setattr(
        server,
        "authenticate_request",
        lambda ctx: "engineering",
    )

    monkeypatch.setattr(
        server,
        "retrieve_documents",
        lambda query, role: [],
    )

    ctx = make_context()

    result = server.search_internal_documents(
        "unknown policy",
        ctx,
    )

    assert result == "No authorized documents found for this query."


def test_search_formats_multiple_documents_correctly(monkeypatch):
    mock_documents = [
        Document(
            page_content="Engineering uses Jenkins.",
            metadata={"source": "engineering_ci.md"},
        ),
        Document(
            page_content="Production releases are bi-weekly.",
            metadata={"source": "engineering_release.md"},
        ),
    ]

    monkeypatch.setattr(
        server,
        "authenticate_request",
        lambda ctx: "engineering",
    )

    monkeypatch.setattr(
        server,
        "retrieve_documents",
        lambda query, role: mock_documents,
    )

    ctx = make_context()

    result = server.search_internal_documents(
        "deployment",
        ctx,
    )

    assert "Document 1" in result
    assert "Document 2" in result
    assert "engineering_ci.md" in result
    assert "engineering_release.md" in result
    assert "Engineering uses Jenkins." in result
    assert "Production releases are bi-weekly." in result
