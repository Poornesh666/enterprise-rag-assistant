
from langchain_core.documents import Document

from app.rag.vectorstore import vectordb
from app.core.config import settings

from app.rag.access_policy import get_access_filter
from app.rag.bm25_retriever import retrieve_bm25_documents
from app.rag.fusion import reciprocal_rank_fusion


def retrieve_vector_documents(
    query: str,
    role: str,
    top_k: int | None = None,
) -> list[Document]:
    """
    Retrieve authorized documents using vector search.
    """

    access_filter = get_access_filter(role)

    if top_k is None:
        top_k = settings.top_k

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if not query.strip():
        return []

    if access_filter is None:
        docs = vectordb.similarity_search(
            query,
            k=top_k,
        )

        if not docs:
            docs = vectordb.similarity_search(
                query,
                k=top_k,
                filter={
                    "role": {
                        "$in": [
                            "engineering",
                            "finance",
                            "hr",
                            "marketing",
                            "general",
                        ]
                    }
                },
            )

    else:
        docs = vectordb.similarity_search(
            query,
            k=top_k,
            filter=access_filter,
        )

    return docs


def retrieve_hybrid_documents(
    query: str,
    role: str,
    top_k: int | None = None,
) -> list[Document]:
    """
    Combine vector and BM25 retrieval using RRF.
    """

    get_access_filter(role)

    if top_k is None:
        top_k = settings.top_k

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if not query.strip():
        return []

    candidate_k = max(
        top_k,
        settings.hybrid_candidate_k,
    )

    vector_docs = retrieve_vector_documents(
        query=query,
        role=role,
        top_k=candidate_k,
    )

    bm25_docs = retrieve_bm25_documents(
        query=query,
        role=role,
        top_k=candidate_k,
    )

    return reciprocal_rank_fusion(
        rankings=[vector_docs, bm25_docs],
        top_k=top_k,
        rrf_k=settings.rrf_k,
    )


def retrieve_documents(
    query: str,
    role: str,
    mode: str | None = None,
    top_k: int | None = None,
) -> list[Document]:
    """
    Unified retrieval interface.

    Supported modes:
        - vector
        - bm25
        - hybrid
    """

    if mode is None:
        mode = settings.retrieval_mode

    mode = mode.strip().lower()

    if mode == "vector":
        return retrieve_vector_documents(
            query=query,
            role=role,
            top_k=top_k,
        )

    if mode == "bm25":
        return retrieve_bm25_documents(
            query=query,
            role=role,
            top_k=top_k,
        )

    if mode == "hybrid":
        return retrieve_hybrid_documents(
            query=query,
            role=role,
            top_k=top_k,
        )

    raise ValueError(
        f"Unsupported retrieval mode: {mode}"
    )
