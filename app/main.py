"""
main.py
--------
FastAPI application serving the integrated Enterprise RAG Assistant.
"""

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

load_dotenv()

from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.core.config import settings
from app.core.database import get_db, init_db
from app.core.exceptions import global_exception_handler
from app.core.logging import logger
from app.models.users import User  # noqa: F401 - register ORM table metadata
from app.rag.vectorstore import get_vectordb, verify_vectorstore_ready
from app.web.dependencies import STATIC_DIR
from app.web.routes import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite tables and verify ChromaDB + ONNX readiness on startup."""
    init_db()
    chunk_count = verify_vectorstore_ready()
    app.state.ready = True
    app.state.vector_chunks = chunk_count
    logger.info("Enterprise RAG Assistant startup checks passed.")
    yield


app = FastAPI(
    title="Enterprise RAG Assistant",
    description="Role-Based AI Assistant powered by FastAPI, ChromaDB, ONNX, Groq and JWT.",
    version="2.0.0",
    lifespan=lifespan,
)


app.add_exception_handler(
    Exception,
    global_exception_handler,
)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(web_router)
app.include_router(auth_router)
app.include_router(chat_router)


if settings.cors_allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )


@app.get("/health")
def health(db: Session = Depends(get_db)):
    """Readiness and liveness check verifying SQLite and ChromaDB availability."""
    try:
        db.execute(text("SELECT 1"))
        count = get_vectordb()._collection.count()
        if count <= 0:
            raise RuntimeError("Vector collection is empty.")
    except Exception:
        logger.exception("Health check failed.")
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy"},
        )

    return {
        "status": "healthy",
        "chunks": count,
    }
