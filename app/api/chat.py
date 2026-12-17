from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.core.logging import logger
from app.core.rate_limit import chat_rate_limiter, enforce_api_rate_limit
from app.core.security import get_current_user

from app.schemas.chat import ChatRequest
from app.schemas.responses import ChatResponse

from app.services.chat_service import (
    RAGCapacityError,
    execute_rag_query,
    rag_graph,
)


router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(
    http_request: Request,
    request: ChatRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Generate a role-aware response using the LangGraph RAG workflow.
    """
    enforce_api_rate_limit(
        chat_rate_limiter,
        http_request,
        key_prefix=f"chat:{current_user['username']}:",
    )

    logger.info(
        f"Chat request from user '{current_user['username']}' "
        f"with role '{current_user['role']}'"
    )

    try:
        result = await run_in_threadpool(
            execute_rag_query,
            request.message,
            current_user["role"],
        )
    except RAGCapacityError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    logger.info(f"Retrieved {result.documents_count} document(s).")

    if result.documents_count == 0:
        logger.warning(
            f"No documents found for role '{current_user['role']}'."
        )
        raise HTTPException(
            status_code=404,
            detail=f"No documents found for role '{current_user['role']}'.",
        )

    logger.info("Response generated successfully.")

    return {
        "username": current_user["username"],
        "role": current_user["role"],
        "query": request.message,
        "response": result.answer,
    }