"""Shared authentication and user registration services."""

from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.crud.user import create_user, get_user_by_username
from app.models.users import User


class UsernameAlreadyExistsError(Exception):
    """Raised when attempting to register an already taken username."""


def authenticate_user(
    db: Session,
    username: str,
    password: str,
) -> User | None:
    """Verify user credentials and return the User record if valid."""
    user = get_user_by_username(db, username)
    if not user or not verify_password(password, user.password):
        return None
    return user


def issue_user_token(user: User) -> str:
    """Create a signed JWT access token for an authenticated user."""
    return create_access_token(
        {
            "sub": user.username,
            "role": user.role,
        }
    )


def register_employee_user(
    db: Session,
    username: str,
    password: str,
) -> User:
    """Register a new user account, always enforcing the employee role."""
    existing_user = get_user_by_username(db, username)
    if existing_user:
        raise UsernameAlreadyExistsError("Username already exists.")

    return create_user(
        db=db,
        username=username,
        password=password,
        role="employee",
    )
