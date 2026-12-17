"""Lazy, single-worker ChromaDB vectorstore and ONNX embedding lifecycle."""

from pathlib import Path
import threading

import chromadb
from langchain_chroma import Chroma

from app.core.config import settings
from app.core.logging import logger
from app.rag.embeddings import ChromaONNXEmbeddings


_lock = threading.RLock()
_embedding_function: ChromaONNXEmbeddings | None = None
_client: chromadb.ClientAPI | None = None
_vectordb: Chroma | None = None


def get_embedding_function() -> ChromaONNXEmbeddings:
    """Return the process-wide ONNX embedding adapter, warming it once."""
    global _embedding_function
    if _embedding_function is None:
        with _lock:
            if _embedding_function is None:
                ef = ChromaONNXEmbeddings(
                    intra_op_num_threads=settings.onnx_intra_op_threads,
                    inter_op_num_threads=settings.onnx_inter_op_threads,
                )
                ef.warmup()
                _embedding_function = ef
                logger.info("Initialized ONNX embedding model (all-MiniLM-L6-v2).")
    return _embedding_function


def _get_chroma_client() -> chromadb.ClientAPI:
    """Return the process-wide PersistentClient for the configured index path."""
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = chromadb.PersistentClient(
                    path=settings.chroma_db_path
                )
    return _client


def get_vectordb() -> Chroma:
    """Return the process-wide LangChain Chroma vectorstore."""
    global _vectordb
    if _vectordb is None:
        with _lock:
            if _vectordb is None:
                client = _get_chroma_client()
                _vectordb = Chroma(
                    client=client,
                    embedding_function=get_embedding_function(),
                    collection_name=settings.collection_name,
                )
    return _vectordb


def verify_vectorstore_ready() -> int:
    """
    Verify that the persistent ChromaDB directory and collection exist and are populated.

    Does not silently create an empty collection if the index is missing.
    """
    chroma_path = Path(settings.chroma_db_path)
    sqlite_file = chroma_path / "chroma.sqlite3"
    if not chroma_path.is_dir() or not sqlite_file.is_file():
        raise RuntimeError(
            f"ChromaDB index directory is missing or incomplete: {chroma_path}"
        )

    client = _get_chroma_client()
    try:
        collection = client.get_collection(settings.collection_name)
        count = collection.count()
    except Exception as exc:
        raise RuntimeError(
            f"Expected ChromaDB collection '{settings.collection_name}' is unavailable."
        ) from exc

    if count <= 0:
        raise RuntimeError(
            f"ChromaDB collection '{settings.collection_name}' is empty (0 chunks)."
        )

    # Warm the single ONNX embedding model and LangChain Chroma handle once at startup.
    get_vectordb()
    logger.info(
        f"Verified ChromaDB collection '{settings.collection_name}' with {count} chunks."
    )
    return count


class LazyVectorDB:
    """Proxy deferring ChromaDB and ONNX initialization until first use or startup."""

    def __getattr__(self, item: str):
        return getattr(get_vectordb(), item)


vectordb = LazyVectorDB()
