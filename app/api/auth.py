# =========================================================
# Authentication Endpoints
# =========================================================

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.logging import logger
from app.core.rate_limit import (
    enforce_api_rate_limit,
    login_rate_limiter,
    register_rate_limiter,
)
from app.core.security import get_current_user
from app.schemas.register import RegisterRequest
from app.schemas.responses import LoginResponse, TestResponse
from app.services.auth_service import (
    UsernameAlreadyExistsError,
    authenticate_user,
    issue_user_token,
    register_employee_user,
)

router = APIRouter()

@router.post("/register")
def register(
    http_request: Request,
    request: RegisterRequest,
    db: Session = Depends(get_db),
):
    enforce_api_rate_limit(register_rate_limiter, http_request, key_prefix="register:")

    try:
        user = register_employee_user(
            db=db,
            username=request.username,
            password=request.password,
        )
    except UsernameAlreadyExistsError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return {
        "message": "User registered successfully.",
        "username": user.username,
        "role": user.role,
    }

@router.post("/login", response_model=LoginResponse)
def login(
    http_request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """
    Authenticate a user and return a JWT access token.
    """
    enforce_api_rate_limit(login_rate_limiter, http_request, key_prefix="login:")

    user = authenticate_user(
        db=db,
        username=form_data.username,
        password=form_data.password,
    )

    if not user:
        logger.warning(f"Failed login attempt for '{form_data.username}'.")
        
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password.",
        )

    token = issue_user_token(user)

    logger.info(f"User '{form_data.username}' logged in successfully.")

    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
    }



@router.get("/test", response_model=TestResponse)
def test(current_user: dict = Depends(get_current_user)):
    """
    Test endpoint for verifying JWT authentication.
    """

    return {
        "message": f"Hello {current_user['username']}!",
        "role": current_user["role"],
    }