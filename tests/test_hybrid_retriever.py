
from unittest.mock import Mock

import pytest
from langchain_core.documents import Document

import app.rag.retriever as retriever


def make_doc(doc_id):
    return Document(
        id=doc_id,
        page_content=f"Document {doc_id}",
        metadata={"role": "engineering"},
    )


@pytest.fixture
def mock_retrievers(monkeypatch):
    vector = Mock(
        return_value=[
            make_doc("A"),
            make_doc("B"),
            make_doc("C"),
        ]
    )

    bm25 = Mock(
        return_value=[
            make_doc("B"),
            make_doc("D"),
            make_doc("A"),
        ]
    )

    monkeypatch.setattr(
        retriever,
        "retrieve_vector_documents",
        vector,
    )

    monkeypatch.setattr(
        retriever,
        "retrieve_bm25_documents",
        bm25,
    )

    monkeypatch.setattr(
        retriever.settings,
        "hybrid_candidate_k",
        20,
    )

    monkeypatch.setattr(
        retriever.settings,
        "rrf_k",
        60,
    )

    return vector, bm25


def test_hybrid_combines_both_retrievers(mock_retrievers):
    docs = retriever.retrieve_documents(
        "deployment",
        "engineering",
        mode="hybrid",
        top_k=4,
    )

    assert [doc.id for doc in docs] == [
        "B", "A", "D", "C"
    ]


def test_hybrid_passes_role_to_both_retrievers(
    mock_retrievers,
):
    vector, bm25 = mock_retrievers

    retriever.retrieve_hybrid_documents(
        "deployment",
        "engineering",
        top_k=5,
    )

    expected = {
        "query": "deployment",
        "role": "engineering",
        "top_k": 20,
    }

    vector.assert_called_once_with(**expected)
    bm25.assert_called_once_with(**expected)


def test_hybrid_respects_top_k(mock_retrievers):
    docs = retriever.retrieve_hybrid_documents(
        "deployment",
        "engineering",
        top_k=2,
    )

    assert len(docs) == 2


def test_hybrid_handles_empty_bm25(mock_retrievers):
    vector, bm25 = mock_retrievers
    bm25.return_value = []

    docs = retriever.retrieve_hybrid_documents(
        "deployment",
        "engineering",
    )

    assert [doc.id for doc in docs] == [
        "A", "B", "C"
    ]


def test_hybrid_handles_empty_results(mock_retrievers):
    vector, bm25 = mock_retrievers

    vector.return_value = []
    bm25.return_value = []

    assert retriever.retrieve_hybrid_documents(
        "deployment",
        "engineering",
    ) == []


def test_hybrid_rejects_unknown_role(mock_retrievers):
    vector, bm25 = mock_retrievers

    with pytest.raises(ValueError, match="Unknown role"):
        retriever.retrieve_hybrid_documents(
            "deployment",
            "unknown",
        )

    vector.assert_not_called()
    bm25.assert_not_called()


def test_vector_mode(mock_retrievers):
    vector, bm25 = mock_retrievers

    retriever.retrieve_documents(
        "deployment",
        "engineering",
        mode="vector",
    )

    vector.assert_called_once()
    bm25.assert_not_called()


def test_bm25_mode(mock_retrievers):
    vector, bm25 = mock_retrievers

    retriever.retrieve_documents(
        "deployment",
        "engineering",
        mode="bm25",
    )

    bm25.assert_called_once()
    vector.assert_not_called()


def test_default_mode(mock_retrievers, monkeypatch):
    vector, bm25 = mock_retrievers

    monkeypatch.setattr(
        retriever.settings,
        "retrieval_mode",
        "hybrid",
    )

    retriever.retrieve_documents(
        "deployment",
        "engineering",
    )

    vector.assert_called_once()
    bm25.assert_called_once()


def test_invalid_retrieval_mode():
    with pytest.raises(
        ValueError,
        match="Unsupported retrieval mode",
    ):
        retriever.retrieve_documents(
            "deployment",
            "engineering",
            mode="invalid",
        )
     