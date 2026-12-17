# ---------------------------------------------------------
# Stage 1: Build ONNX model cache & synthetic ChromaDB index
# ---------------------------------------------------------
FROM python:3.11-slim AS builder

ENV HOME=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir langchain-community==0.4.2 langchain-text-splitters==1.1.2

COPY app/core ./app/core
COPY app/rag ./app/rag
COPY resources/documents ./resources/documents

# Pre-download the ONNX MiniLM model and build the ChromaDB index reproducibly
RUN GROQ_API_KEY=build-placeholder \
    GROQ_MODEL=openai/gpt-oss-20b \
    CHROMA_DB_PATH=app/chroma_db \
    COLLECTION_NAME=finsolve_docs \
    TOP_K=5 \
    SECRET_KEY=build-placeholder \
    ACCESS_TOKEN_EXPIRE_MINUTES=60 \
    ALGORITHM=HS256 \
    python -c "from app.rag.embeddings import ChromaONNXEmbeddings; ChromaONNXEmbeddings().warmup()" \
    && GROQ_API_KEY=build-placeholder \
       GROQ_MODEL=openai/gpt-oss-20b \
       CHROMA_DB_PATH=app/chroma_db \
       COLLECTION_NAME=finsolve_docs \
       TOP_K=5 \
       SECRET_KEY=build-placeholder \
       ACCESS_TOKEN_EXPIRE_MINUTES=60 \
       ALGORITHM=HS256 \
       python -m app.rag.embed_documents

# ---------------------------------------------------------
# Stage 2: Minimal production runtime image
# ---------------------------------------------------------
FROM python:3.11-slim

ENV HOME=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENVIRONMENT=production \
    COOKIE_SECURE=true \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

RUN addgroup --system appuser \
    && adduser --system --ingroup appuser --home /app appuser \
    && chown appuser:appuser /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser entrypoint.sh ./.env.example ./
COPY --from=builder --chown=appuser:appuser /app/.cache /app/.cache
COPY --from=builder --chown=appuser:appuser /app/app/chroma_db /app/app/chroma_db

RUN sed -i 's/\r$//' /app/entrypoint.sh \
    && chmod +x /app/entrypoint.sh

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=5)" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
