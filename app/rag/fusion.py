
from langchain_core.documents import Document


def reciprocal_rank_fusion(
    rankings: list[list[Document]],
    top_k: int = 5,
    rrf_k: int = 60,
) -> list[Document]:
    """
    Combine multiple ranked document lists using RRF.
    """

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if rrf_k <= 0:
        raise ValueError("rrf_k must be greater than zero.")

    scores: dict[str, float] = {}
    documents: dict[str, Document] = {}

    for ranking in rankings:
        seen = set()

        for rank, document in enumerate(ranking, start=1):
            doc_id = document.id

            if not doc_id:
                raise ValueError(
                    "Document ID is required for rank fusion."
                )

            # Prevent duplicate contributions from one retriever.
            if doc_id in seen:
                continue

            seen.add(doc_id)

            scores[doc_id] = (
                scores.get(doc_id, 0.0)
                + 1.0 / (rrf_k + rank)
            )

            documents.setdefault(doc_id, document)

    ranked_ids = sorted(
        scores,
        key=lambda doc_id: (-scores[doc_id], doc_id),
    )

    return [
        documents[doc_id]
        for doc_id in ranked_ids[:top_k]
    ]
