from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_current_user
from app.core.logging import logger

from app.schemas.chat import ChatRequest
from app.schemas.responses import ChatResponse

from app.rag.graph import build_rag_graph


router = APIRouter()

# Build the graph once when the module loads.
rag_graph = build_rag_graph()


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Generate a role-aware response using the LangGraph RAG workflow.
    """

    logger.info(
        f"Chat request from user '{current_user['username']}' "
        f"with role '{current_user['role']}'"
    )

    result = rag_graph.invoke({
        "question": request.message,
        "role": current_user["role"],
        "documents": [],
        "answer": "",
    })

    docs = result["documents"]

    logger.info(f"Retrieved {len(docs)} document(s).")

    if not docs:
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
        "response": result["answer"],
    }