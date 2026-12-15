
from unittest.mock import Mock

import pytest

import app.rag.bm25_retriever as retriever


@pytest.fixture
def mock_vectordb(monkeypatch):
    fake_db = Mock()

    fake_db.get.return_value = {
        "ids": ["doc-1", "doc-2", "doc-3", "doc-4"],
        "documents": [
            "ArgoCD manages Kubernetes deployments",
            "Python application testing framework",
            "Database backup and recovery",
            "Network monitoring and alerting",
        ],
        "metadatas": [
            {"role": "engineering", "category": "engineering"}
            for _ in range(4)
        ],
    }

    monkeypatch.setattr(retriever, "vectordb", fake_db)
    monkeypatch.setattr(retriever.settings, "top_k", 5)

    return fake_db


def test_tokenization():
    assert retriever.tokenize("ArgoCD, GitOps!") == [
        "argocd", "gitops"
    ]


def test_bm25_keyword_relevance(mock_vectordb):
    docs = retriever.retrieve_bm25_documents(
        "ArgoCD Kubernetes",
        "engineering",
    )

    assert len(docs) == 1
    assert docs[0].id == "doc-1"
    assert "ArgoCD" in docs[0].page_content


@pytest.mark.parametrize(
    "role, expected_filter",
    [
        ("engineering", {"role": "engineering"}),
        ("finance", {"role": "finance"}),
        ("hr", {"role": "hr"}),
        ("marketing", {"role": "marketing"}),
        ("employee", {"category": "general"}),
        ("ENGINEERING", {"role": "engineering"}),
    ],
)
def test_bm25_access_filter(
    mock_vectordb, role, expected_filter
):
    retriever.retrieve_bm25_documents("deployment", role)

    mock_vectordb.get.assert_called_once_with(
        where=expected_filter,
        include=["documents", "metadatas"],
    )


def test_executive_unrestricted_access(mock_vectordb):
    retriever.retrieve_bm25_documents(
        "deployment",
        "c-levelexecutives",
    )

    mock_vectordb.get.assert_called_once_with(
        include=["documents", "metadatas"],
    )


def test_unknown_role_rejected(mock_vectordb):
    with pytest.raises(ValueError, match="Unknown role"):
        retriever.retrieve_bm25_documents(
            "confidential information",
            "unknown",
        )

    mock_vectordb.get.assert_not_called()


def test_no_keyword_matches(mock_vectordb):
    docs = retriever.retrieve_bm25_documents(
        "nonexistentkeyword",
        "engineering",
    )

    assert docs == []


def test_empty_query(mock_vectordb):
    docs = retriever.retrieve_bm25_documents(
        "   ",
        "engineering",
    )

    assert docs == []
    mock_vectordb.get.assert_not_called()


def test_empty_corpus(mock_vectordb):
    mock_vectordb.get.return_value = {
        "ids": [],
        "documents": [],
        "metadatas": [],
    }

    docs = retriever.retrieve_bm25_documents(
        "deployment",
        "engineering",
    )

    assert docs == []


def test_top_k_limit(mock_vectordb):
    docs = retriever.retrieve_bm25_documents(
        "ArgoCD Python Database Network",
        "engineering",
        top_k=2,
    )

    assert len(docs) == 2


def test_invalid_top_k(mock_vectordb):
    with pytest.raises(ValueError):
        retriever.retrieve_bm25_documents(
            "deployment",
            "engineering",
            top_k=0,
        )
