
import re

from rank_bm25 import BM25Okapi
from langchain_core.documents import Document

from app.rag.vectorstore import vectordb
from app.core.config import settings
from app.rag.access_policy import get_access_filter


def tokenize(text: str) -> list[str]:
    """
    Convert text into lowercase word tokens.
    """
    return re.findall(r"\b\w+\b", text.lower())


def retrieve_bm25_documents(
    query: str,
    role: str,
    top_k: int | None = None,
) -> list[Document]:
    """
    Retrieve authorized documents using BM25 keyword ranking.
    """

    # 1. Determine the user's authorized document scope.
    access_filter = get_access_filter(role)

    if top_k is None:
        top_k = settings.top_k

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    query_tokens = tokenize(query)

    if not query_tokens:
        return []

    # 2. Load only authorized chunks from ChromaDB.
    if access_filter is None:
        data = vectordb.get(
            include=["documents", "metadatas"],
        )
    else:
        data = vectordb.get(
            where=access_filter,
            include=["documents", "metadatas"],
        )

    texts = data["documents"] or []
    metadatas = data["metadatas"] or []
    ids = data["ids"]

    if not texts:
        return []

    # 3. Tokenize the document corpus.
    tokenized_corpus = [
        tokenize(text)
        for text in texts
    ]

    if not any(tokenized_corpus):
        return []

    # 4. Build the BM25 index.
    bm25 = BM25Okapi(tokenized_corpus)

    # 5. Calculate relevance scores.
    scores = bm25.get_scores(query_tokens)

    # 6. Exclude chunks without lexical overlap.
    query_terms = set(query_tokens)

    matching_indices = [
        i
        for i, tokens in enumerate(tokenized_corpus)
        if query_terms.intersection(tokens)
    ]

    # 7. Rank matching chunks by BM25 score.
    ranked_indices = sorted(
        matching_indices,
        key=lambda i: (-scores[i], ids[i]),
    )[:top_k]

    # 8. Convert results into LangChain Documents.
    return [
        Document(
            id=ids[i],
            page_content=texts[i],
            metadata=metadatas[i] or {},
        )
        for i in ranked_indices
    ]
