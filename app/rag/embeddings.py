"""Lightweight ONNX embedding adapter backed by ChromaDB's MiniLM model."""

import os
from functools import cached_property
from typing import Any

# Limit numerical library threads before importing numpy/onnxruntime
# to keep memory and CPU footprint predictable on constrained containers.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from chromadb.api.types import DefaultEmbeddingFunction
from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import (
    ONNXMiniLM_L6_V2,
)
from langchain_core.embeddings import Embeddings


class _SingleThreadONNXMiniLM(ONNXMiniLM_L6_V2):
    """
    ONNXMiniLM_L6_V2 configured for single-thread CPU inference.

    This uses the exact same all-MiniLM-L6-v2 ONNX artifact and tokenization
    as ChromaDB's DefaultEmbeddingFunction while avoiding per-call model reloads
    and excessive ONNX Runtime thread pool memory allocation.
    """

    def __init__(
        self,
        intra_op_num_threads: int = 1,
        inter_op_num_threads: int = 1,
    ) -> None:
        super().__init__(preferred_providers=["CPUExecutionProvider"])
        self._intra_op_num_threads = intra_op_num_threads
        self._inter_op_num_threads = inter_op_num_threads

    @cached_property
    def model(self) -> Any:
        so = self.ort.SessionOptions()
        so.log_severity_level = 3
        so.graph_optimization_level = (
            self.ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        )
        so.intra_op_num_threads = self._intra_op_num_threads
        so.inter_op_num_threads = self._inter_op_num_threads
        so.execution_mode = self.ort.ExecutionMode.ORT_SEQUENTIAL

        return self.ort.InferenceSession(
            os.path.join(
                self.DOWNLOAD_PATH,
                self.EXTRACTED_FOLDER_NAME,
                "model.onnx",
            ),
            providers=["CPUExecutionProvider"],
            sess_options=so,
        )


class ChromaONNXEmbeddings(Embeddings):
    """LangChain-compatible embedding adapter using ChromaDB's ONNX MiniLM model."""

    def __init__(
        self,
        intra_op_num_threads: int = 1,
        inter_op_num_threads: int = 1,
    ) -> None:
        # Reference DefaultEmbeddingFunction to guarantee the ChromaDB default
        # ONNX embedding stack is available, while caching one ONNX session.
        self._default_ef_type = DefaultEmbeddingFunction
        self._model = _SingleThreadONNXMiniLM(
            intra_op_num_threads=intra_op_num_threads,
            inter_op_num_threads=inter_op_num_threads,
        )

    def warmup(self) -> None:
        """Eagerly download (if missing) and load the ONNX session once."""
        self._model._download_model_if_not_exists()
        _ = self._model.tokenizer
        _ = self._model.model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of document chunks into 384-dimensional unit vectors."""
        if not texts:
            return []
        embeddings = self._model(texts)
        return [vec.tolist() for vec in embeddings]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query into a 384-dimensional unit vector."""
        embeddings = self._model([text])
        return embeddings[0].tolist()
