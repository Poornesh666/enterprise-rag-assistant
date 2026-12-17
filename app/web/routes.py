"""Server-rendered FastAPI + Jinja2 + HTMX web routes."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.logging import logger
from app.core.rate_limit import (
    chat_rate_limiter,
    get_client_ip,
    login_rate_limiter,
    register_rate_limiter,
)
from app.models.users import User
from app.services.auth_service import (
    UsernameAlreadyExistsError,
    authenticate_user,
    issue_user_token,
    register_employee_user,
)
from app.services.chat_service import RAGCapacityError, execute_rag_query
from app.web.dependencies import (
    apply_security_headers,
    clear_auth_cookie,
    generate_csrf_token,
    get_optional_web_user,
    get_or_create_csrf_token,
    get_suggested_questions,
    set_auth_cookie,
    set_csrf_cookie,
    templates,
    verify_csrf,
)


router = APIRouter(include_in_schema=False)

MAX_QUESTION_LENGTH = 2000


def _is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request", "").lower() == "true"


def _render_error_fragment(
    request: Request,
    message: str,
    status_code: int,
    *,
    headers: dict[str, str] | None = None,
):
    response = templates.TemplateResponse(
        request=request,
        name="partials/error.html",
        context={"error_message": message},
        status_code=status_code,
        headers=headers,
    )
    return apply_security_headers(response)


def _unauthenticated_action_response(request: Request):
    """Handle expired or missing authentication on state-changing UI requests."""
    had_cookie = bool(request.cookies.get(settings.auth_cookie_name))
    login_url = "/ui/login?expired=1" if had_cookie else "/ui/login"

    if _is_htmx(request):
        response = _render_error_fragment(
            request,
            "Your session has expired. Redirecting to sign in...",
            status_code=401,
            headers={"HX-Redirect": login_url},
        )
    else:
        response = RedirectResponse(url=login_url, status_code=303)
        apply_security_headers(response)

    if had_cookie:
        clear_auth_cookie(response)
    return response


@router.get("/")
def root_redirect(
    current_user: User | None = Depends(get_optional_web_user),
):
    """Redirect browser visitors to chat if authenticated, otherwise to login."""
    target = "/ui/chat" if current_user else "/ui/login"
    response = RedirectResponse(url=target, status_code=303)
    return apply_security_headers(response)


@router.get("/ui/login")
def login_page(
    request: Request,
    current_user: User | None = Depends(get_optional_web_user),
):
    """Render the login page or redirect already authenticated users."""
    if current_user is not None:
        response = RedirectResponse(url="/ui/chat", status_code=303)
        return apply_security_headers(response)

    csrf_token = get_or_create_csrf_token(request)
    registered = request.query_params.get("registered") == "1"
    expired = request.query_params.get("expired") == "1"

    response = templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "csrf_token": csrf_token,
            "registered": registered,
            "expired": expired,
            "error_message": None,
        },
    )
    set_csrf_cookie(response, csrf_token)
    if request.cookies.get(settings.auth_cookie_name):
        clear_auth_cookie(response)
    return apply_security_headers(response)


@router.post("/ui/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    csrf_token: str | None = Form(None),
    db: Session = Depends(get_db),
):
    """Authenticate a browser user and store the JWT in an HttpOnly cookie."""
    submitted_csrf = csrf_token or request.headers.get("X-CSRF-Token")
    if not verify_csrf(request, submitted_csrf):
        logger.warning("CSRF validation failed on /ui/login.")
        msg = "Security verification failed. Please refresh the page and try again."
        if _is_htmx(request):
            return _render_error_fragment(request, msg, status_code=403)
        new_csrf = get_or_create_csrf_token(request)
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"csrf_token": new_csrf, "error_message": msg},
            status_code=403,
        )
        set_csrf_cookie(resp, new_csrf)
        return apply_security_headers(resp)

    clean_username = username.strip()
    if not clean_username or not password:
        msg = "Please enter both your username and password."
        if _is_htmx(request):
            return _render_error_fragment(request, msg, status_code=400)
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": msg,
            },
            status_code=400,
        )
        return apply_security_headers(resp)

    retry_after = login_rate_limiter.check(f"login:{get_client_ip(request)}")
    if retry_after is not None:
        msg = "Too many login attempts. Please wait a moment and try again."
        if _is_htmx(request):
            return _render_error_fragment(
                request,
                msg,
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": msg,
            },
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
        return apply_security_headers(resp)

    user = authenticate_user(db, clean_username, password)
    if user is None:
        logger.warning(f"Failed web login attempt for '{clean_username}'.")
        msg = "Invalid username or password."
        if _is_htmx(request):
            return _render_error_fragment(request, msg, status_code=401)
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": msg,
            },
            status_code=401,
        )
        return apply_security_headers(resp)

    token = issue_user_token(user)
    rotated_csrf = generate_csrf_token()
    logger.info(f"User '{user.username}' signed in via web UI.")

    if _is_htmx(request):
        response = Response(
            status_code=200,
            headers={"HX-Redirect": "/ui/chat"},
        )
    else:
        response = RedirectResponse(url="/ui/chat", status_code=303)

    set_auth_cookie(response, token)
    set_csrf_cookie(response, rotated_csrf)
    return apply_security_headers(response)


@router.get("/ui/register")
def register_page(
    request: Request,
    current_user: User | None = Depends(get_optional_web_user),
):
    """Render the public employee registration page."""
    if current_user is not None:
        response = RedirectResponse(url="/ui/chat", status_code=303)
        return apply_security_headers(response)

    csrf_token = get_or_create_csrf_token(request)
    response = templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "csrf_token": csrf_token,
            "error_message": None,
        },
    )
    set_csrf_cookie(response, csrf_token)
    return apply_security_headers(response)


@router.post("/ui/register")
def register_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    confirm_password: str = Form(""),
    csrf_token: str | None = Form(None),
    db: Session = Depends(get_db),
):
    """Register a new employee-level user account with server-side validation."""
    submitted_csrf = csrf_token or request.headers.get("X-CSRF-Token")
    if not verify_csrf(request, submitted_csrf):
        logger.warning("CSRF validation failed on /ui/register.")
        msg = "Security verification failed. Please refresh the page and try again."
        if _is_htmx(request):
            return _render_error_fragment(request, msg, status_code=403)
        new_csrf = get_or_create_csrf_token(request)
        resp = templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"csrf_token": new_csrf, "error_message": msg},
            status_code=403,
        )
        set_csrf_cookie(resp, new_csrf)
        return apply_security_headers(resp)

    clean_username = username.strip()
    validation_error: str | None = None
    if len(clean_username) < 3 or len(clean_username) > 50:
        validation_error = "Username must be between 3 and 50 characters."
    elif any(ch.isspace() for ch in clean_username):
        validation_error = "Username cannot contain spaces."
    elif len(password) < 6:
        validation_error = "Password must be at least 6 characters long."
    elif password != confirm_password:
        validation_error = "Passwords do not match."

    if validation_error:
        if _is_htmx(request):
            return _render_error_fragment(request, validation_error, status_code=400)
        resp = templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": validation_error,
            },
            status_code=400,
        )
        return apply_security_headers(resp)

    retry_after = register_rate_limiter.check(f"register:{get_client_ip(request)}")
    if retry_after is not None:
        msg = "Too many registration attempts. Please wait a moment and try again."
        if _is_htmx(request):
            return _render_error_fragment(
                request,
                msg,
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        resp = templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": msg,
            },
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
        return apply_security_headers(resp)

    try:
        user = register_employee_user(
            db=db,
            username=clean_username,
            password=password,
        )
    except UsernameAlreadyExistsError as exc:
        msg = str(exc)
        if _is_htmx(request):
            return _render_error_fragment(request, msg, status_code=409)
        resp = templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "csrf_token": get_or_create_csrf_token(request),
                "error_message": msg,
            },
            status_code=409,
        )
        return apply_security_headers(resp)

    logger.info(f"Registered new employee user '{user.username}' via web UI.")

    if _is_htmx(request):
        return apply_security_headers(
            Response(
                status_code=200,
                headers={"HX-Redirect": "/ui/login?registered=1"},
            )
        )

    response = RedirectResponse(url="/ui/login?registered=1", status_code=303)
    return apply_security_headers(response)


@router.get("/ui/chat")
def chat_page(
    request: Request,
    current_user: User | None = Depends(get_optional_web_user),
):
    """Render the authenticated role-aware enterprise chat interface."""
    if current_user is None:
        had_cookie = bool(request.cookies.get(settings.auth_cookie_name))
        target = "/ui/login?expired=1" if had_cookie else "/ui/login"
        response = RedirectResponse(url=target, status_code=303)
        if had_cookie:
            clear_auth_cookie(response)
        return apply_security_headers(response)

    csrf_token = get_or_create_csrf_token(request)
    suggested_questions = get_suggested_questions(current_user.role)

    response = templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={
            "user": current_user,
            "csrf_token": csrf_token,
            "suggested_questions": suggested_questions,
        },
    )
    set_csrf_cookie(response, csrf_token)
    return apply_security_headers(response)


@router.post("/ui/chat")
def chat_submit(
    request: Request,
    message: str = Form(""),
    csrf_token: str | None = Form(None),
    current_user: User | None = Depends(get_optional_web_user),
):
    """Execute the LangGraph RAG pipeline for an authenticated user and return HTML."""
    if current_user is None:
        return _unauthenticated_action_response(request)

    submitted_csrf = csrf_token or request.headers.get("X-CSRF-Token")
    if not verify_csrf(request, submitted_csrf):
        logger.warning(f"CSRF validation failed on /ui/chat for '{current_user.username}'.")
        return _render_error_fragment(
            request,
            "Security verification failed. Please refresh the page and try again.",
            status_code=403,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )

    question = message.strip()
    if not question:
        return _render_error_fragment(
            request,
            "Please enter a question before sending.",
            status_code=400,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )

    if len(question) > MAX_QUESTION_LENGTH:
        return _render_error_fragment(
            request,
            f"Question is too long (maximum {MAX_QUESTION_LENGTH} characters).",
            status_code=400,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )

    retry_after = chat_rate_limiter.check(
        f"chat:{current_user.username}:{get_client_ip(request)}"
    )
    if retry_after is not None:
        return _render_error_fragment(
            request,
            "You are sending questions too quickly. Please wait a moment and try again.",
            status_code=429,
            headers={
                "HX-Retarget": "#chat-error",
                "HX-Reswap": "innerHTML",
                "Retry-After": str(retry_after),
            },
        )

    logger.info(
        f"Web chat request from user '{current_user.username}' "
        f"with role '{current_user.role}'"
    )

    try:
        result = execute_rag_query(
            question=question,
            role=current_user.role,
        )
    except RAGCapacityError as exc:
        return _render_error_fragment(
            request,
            str(exc),
            status_code=503,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )
    except HTTPException as exc:
        logger.error(f"RAG execution HTTP error ({exc.status_code}): {exc.detail}")
        return _render_error_fragment(
            request,
            "The AI service is temporarily unavailable. Please try again in a moment.",
            status_code=503,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )
    except ValueError as exc:
        logger.warning(f"Invalid RAG query input: {exc}")
        return _render_error_fragment(
            request,
            "Unable to process your request. Please verify your input and try again.",
            status_code=400,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )
    except Exception:
        logger.exception("Unexpected error during web RAG chat execution.")
        return _render_error_fragment(
            request,
            "An unexpected error occurred while generating your response. Please try again.",
            status_code=500,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )

    no_documents = result.documents_count == 0
    if no_documents:
        logger.info(
            f"No documents found for role '{current_user.role}' on web chat query."
        )
        answer_text = (
            f"No authorized documents matched your question for your current role "
            f"({current_user.role}). Try rephrasing or asking about topics within your "
            f"department access."
        )
    else:
        answer_text = result.answer

    response = templates.TemplateResponse(
        request=request,
        name="partials/chat_response.html",
        context={
            "question": question,
            "answer": answer_text,
            "role": current_user.role,
            "latency": f"{result.latency_seconds:.2f}",
            "no_documents": no_documents,
        },
    )
    return apply_security_headers(response)


@router.post("/ui/chat/clear")
def chat_clear(
    request: Request,
    csrf_token: str | None = Form(None),
    current_user: User | None = Depends(get_optional_web_user),
):
    """Clear the displayed conversation and restore the role-specific welcome screen."""
    if current_user is None:
        return _unauthenticated_action_response(request)

    submitted_csrf = csrf_token or request.headers.get("X-CSRF-Token")
    if not verify_csrf(request, submitted_csrf):
        logger.warning(
            f"CSRF validation failed on /ui/chat/clear for '{current_user.username}'."
        )
        return _render_error_fragment(
            request,
            "Security verification failed. Please refresh the page and try again.",
            status_code=403,
            headers={"HX-Retarget": "#chat-error", "HX-Reswap": "innerHTML"},
        )

    suggested_questions = get_suggested_questions(current_user.role)
    response = templates.TemplateResponse(
        request=request,
        name="partials/welcome.html",
        context={
            "user": current_user,
            "suggested_questions": suggested_questions,
            "clear_error": True,
        },
    )
    return apply_security_headers(response)


@router.post("/ui/logout")
def logout_submit(
    request: Request,
    csrf_token: str | None = Form(None),
):
    """Clear the authentication cookie and redirect the user to the login page."""
    submitted_csrf = csrf_token or request.headers.get("X-CSRF-Token")
    if not verify_csrf(request, submitted_csrf):
        logger.warning("CSRF validation failed on /ui/logout.")
        return _render_error_fragment(
            request,
            "Security verification failed. Please refresh the page and try again.",
            status_code=403,
        )

    rotated_csrf = generate_csrf_token()
    if _is_htmx(request):
        response = Response(
            status_code=200,
            headers={"HX-Redirect": "/ui/login"},
        )
    else:
        response = RedirectResponse(url="/ui/login", status_code=303)

    clear_auth_cookie(response)
    set_csrf_cookie(response, rotated_csrf)
    return apply_security_headers(response)
