"""Web frontend dependencies, templates, cookie auth, and CSRF utilities."""

import hashlib
import hmac
from pathlib import Path
import secrets

from fastapi import Depends, Request, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.logging import logger
from app.core.security import verify_access_token
from app.crud.user import get_user_by_username
from app.models.users import User
from app.rag.access_policy import normalize_role


APP_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


ROLE_SUGGESTED_QUESTIONS: dict[str, list[str]] = {
    "employee": [
        "What is FinSolve's leave and PTO policy?",
        "How do employee reimbursements and travel expenses work?",
        "What are FinSolve Technologies' core values?",
    ],
    "general": [
        "What is FinSolve's leave and PTO policy?",
        "How do employee reimbursements and travel expenses work?",
        "What are FinSolve Technologies' core values?",
    ],
    "engineering": [
        "What is FinSolve's high-level system architecture?",
        "What SDLC, testing, and deployment practices does engineering follow?",
        "What security and compliance frameworks are used in engineering?",
    ],
    "finance": [
        "How much did FinSolve's revenue grow in 2024?",
        "What were the primary expense categories in 2024?",
        "What is FinSolve's gross margin and cash flow from operations?",
    ],
    "hr": [
        "Which employees have the highest performance ratings in HR records?",
        "What are the leave balances and attendance trends across departments?",
        "Which HR managers or leads are listed in the HR dataset?",
    ],
    "marketing": [
        "How did the InstantWire Global Expansion campaign perform in 2024?",
        "What was the ROI of FinSolve's 2024 digital and event marketing?",
        "What customer demographics and geographic trends stood out in 2024?",
    ],
    "c-levelexecutives": [
        "Summarize FinSolve's 2024 revenue growth, gross margin, and key expenses.",
        "How did the 2024 marketing campaigns perform in acquisition and ROI?",
        "What is FinSolve's engineering architecture and security posture?",
    ],
}


def get_suggested_questions(role: str) -> list[str]:
    """Return role-appropriate starter questions from synthetic enterprise docs."""
    try:
        normalized = normalize_role(role)
    except ValueError:
        normalized = "employee"
    return ROLE_SUGGESTED_QUESTIONS.get(
        normalized,
        ROLE_SUGGESTED_QUESTIONS["employee"],
    )


def _sign_csrf_nonce(nonce: str) -> str:
    """Create an HMAC-SHA256 signature for a CSRF nonce."""
    signature = hmac.new(
        settings.secret_key.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{signature}"


def generate_csrf_token() -> str:
    """Generate a new signed CSRF token."""
    nonce = secrets.token_urlsafe(32)
    return _sign_csrf_nonce(nonce)


def is_valid_csrf_token(token: str | None) -> bool:
    """Verify the structural integrity and HMAC signature of a CSRF token."""
    if not token or "." not in token:
        return False

    nonce, provided_sig = token.split(".", 1)
    if not nonce or not provided_sig:
        return False

    expected = _sign_csrf_nonce(nonce)
    return secrets.compare_digest(token, expected)


def get_or_create_csrf_token(request: Request) -> str:
    """Reuse a valid CSRF cookie token or generate a fresh one."""
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    if is_valid_csrf_token(cookie_token):
        return cookie_token
    return generate_csrf_token()


def verify_csrf(request: Request, submitted_token: str | None) -> bool:
    """Validate double-submit CSRF cookie against the submitted form or header token."""
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    if not cookie_token or not submitted_token:
        return False
    if not is_valid_csrf_token(cookie_token):
        return False
    return secrets.compare_digest(cookie_token, submitted_token)


def set_csrf_cookie(response: Response, token: str) -> None:
    """Attach the CSRF token in an HttpOnly SameSite cookie."""
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        httponly=True,
        secure=settings.use_secure_cookies,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )


def set_auth_cookie(response: Response, token: str) -> None:
    """Attach the JWT access token in an HttpOnly SameSite cookie."""
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        secure=settings.use_secure_cookies,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    """Remove the browser authentication cookie."""
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=settings.use_secure_cookies,
        samesite=settings.cookie_samesite,
    )


def apply_security_headers(
    response: Response,
    *,
    no_cache: bool = True,
) -> Response:
    """Apply baseline security and cache-control headers to web responses."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'"
    )
    if no_cache:
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
    return response


def get_optional_web_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """
    Validate the HttpOnly JWT cookie and resolve the live User from the database.

    Returns None when unauthenticated, expired, invalid, or user no longer exists.
    """
    token = request.cookies.get(settings.auth_cookie_name)
    if not token:
        return None

    payload = verify_access_token(token)
    if payload is None:
        return None

    user = get_user_by_username(db, payload["username"])
    if user is None:
        return None

    try:
        normalize_role(user.role)
    except ValueError:
        logger.warning(f"User '{user.username}' has invalid role '{user.role}'.")
        return None

    return user
