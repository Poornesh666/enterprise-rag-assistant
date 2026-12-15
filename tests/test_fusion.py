
import pytest
from langchain_core.documents import Document

from app.rag.fusion import reciprocal_rank_fusion


def make_doc(doc_id):
    return Document(
        id=doc_id,
        page_content=f"Document {doc_id}",
    )


def test_rrf_combines_rankings():
    vector = [make_doc("A"), make_doc("B"), make_doc("C")]
    bm25 = [make_doc("B"), make_doc("D"), make_doc("A")]

    results = reciprocal_rank_fusion([vector, bm25])

    assert [doc.id for doc in results] == [
        "B", "A", "D", "C"
    ]


def test_rrf_removes_duplicates():
    doc = make_doc("A")

    results = reciprocal_rank_fusion([[doc], [doc]])

    assert len(results) == 1


def test_rrf_handles_empty_rankings():
    assert reciprocal_rank_fusion([[], []]) == []


def test_rrf_handles_single_retriever():
    docs = [make_doc("A"), make_doc("B")]

    results = reciprocal_rank_fusion([docs, []])

    assert [doc.id for doc in results] == ["A", "B"]


def test_rrf_respects_top_k():
    docs = [make_doc("A"), make_doc("B"), make_doc("C")]

    results = reciprocal_rank_fusion([docs], top_k=2)

    assert len(results) == 2


def test_rrf_rejects_missing_document_id():
    doc = Document(page_content="Missing ID")

    with pytest.raises(ValueError, match="Document ID"):
        reciprocal_rank_fusion([[doc]])


def test_rrf_rejects_invalid_top_k():
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], top_k=0)


def test_rrf_rejects_invalid_constant():
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], rrf_k=0)


def test_rrf_ignores_duplicates_within_one_ranking():
    a = make_doc("A")
    b = make_doc("B")

    results = reciprocal_rank_fusion([
        [b, a, a]
    ])

    assert [doc.id for doc in results] == ["B", "A"]
