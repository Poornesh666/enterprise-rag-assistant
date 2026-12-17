"""Shared RAG chat execution service with concurrency protection."""

from dataclasses import dataclass
import threading
import time

from app.core.config import settings
from app.rag.graph import build_rag_graph


# Build the compiled LangGraph workflow once per application process.
rag_graph = build_rag_graph()

_rag_semaphore = threading.BoundedSemaphore(
    max(1, settings.max_concurrent_rag_requests)
)


class RAGCapacityError(Exception):
    """Raised when concurrent RAG execution slots are exhausted."""


@dataclass(frozen=True)
class ChatExecutionResult:
    """Outcome and timing metadata from executing the RAG pipeline."""

    answer: str
    documents_count: int
    latency_seconds: float


def execute_rag_query(question: str, role: str) -> ChatExecutionResult:
    """Invoke the role-aware LangGraph RAG pipeline with bounded concurrency."""
    acquired = _rag_semaphore.acquire(
        timeout=max(0.1, settings.rag_concurrency_timeout_seconds)
    )
    if not acquired:
        raise RAGCapacityError(
            "The AI assistant is currently handling maximum concurrent requests. "
            "Please try again shortly."
        )

    try:
        start_time = time.perf_counter()
        result = rag_graph.invoke(
            {
                "question": question,
                "role": role,
                "documents": [],
                "answer": "",
            }
        )
        elapsed = time.perf_counter() - start_time
    finally:
        _rag_semaphore.release()

    docs = result["documents"]
    return ChatExecutionResult(
        answer=result["answer"],
        documents_count=len(docs),
        latency_seconds=elapsed,
    )
