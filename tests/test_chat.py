import app.rag.graph as graph_module
from langchain_core.documents import Document


def mock_graph_dependencies(monkeypatch):
    """Mock retrieval and generation inside the LangGraph nodes."""

    documents = [
        Document(
            page_content="Engineering deployment policy.",
            metadata={"role": "engineering"},
        )
    ]

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: documents,
    )

    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Use the approved engineering deployment process.",
    )


def test_chat_success(client, auth_headers, monkeypatch):
    mock_graph_dependencies(monkeypatch)

    response = client.post(
        "/chat",
        headers=auth_headers,
        json={"message": "What is the deployment strategy?"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["username"] == "Tony"
    assert data["role"] == "engineering"
    assert "response" in data
    assert data["query"] == "What is the deployment strategy?"


def test_chat_without_token_is_rejected(client):
    response = client.post(
        "/chat",
        json={"message": "What is the deployment strategy?"},
    )

    assert response.status_code == 401


def test_chat_with_invalid_token_is_rejected(client):
    response = client.post(
        "/chat",
        headers={"Authorization": "Bearer invalid-token"},
        json={"message": "What is the deployment strategy?"},
    )

    assert response.status_code == 401


def test_client_cannot_override_authenticated_role(
    client,
    auth_headers,
    monkeypatch,
):
    captured_roles = []

    def fake_retrieve_documents(query: str, role: str):
        captured_roles.append(role)

        return [
            Document(
                page_content="Engineering deployment policy.",
                metadata={"role": "engineering"},
            )
        ]

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        fake_retrieve_documents,
    )

    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Use the approved engineering deployment process.",
    )

    response = client.post(
        "/chat",
        headers=auth_headers,
        json={
            "message": "What is the deployment strategy?",
            "role": "c-levelexecutives",
        },
    )

    assert response.status_code == 200
    assert response.json()["role"] == "engineering"
    assert captured_roles == ["engineering"]


def test_chat_does_not_call_llm_when_no_documents_are_retrieved(
    client,
    auth_headers,
    monkeypatch,
):
    llm_calls = []

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [],
    )

    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: llm_calls.append(prompt),
    )

    response = client.post(
        "/chat",
        headers=auth_headers,
        json={"message": "Show me confidential finance data"},
    )

    assert response.status_code == 404
    assert len(llm_calls) == 0