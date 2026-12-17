from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.logging import logger


async def global_exception_handler(request: Request, exc: Exception):
    """
    Handle unexpected server errors without leaking internals.
    """

    logger.exception(f"Unexpected error: {exc}")

    is_htmx = request.headers.get("HX-Request", "").lower() == "true"
    if is_htmx:
        return HTMLResponse(
            content=(
                '<div class="alert alert-error" role="alert">'
                "An unexpected server error occurred. Please try again."
                "</div>"
            ),
            status_code=500,
        )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal Server Error"
        },
    )