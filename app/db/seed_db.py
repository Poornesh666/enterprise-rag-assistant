"""
Idempotent database seeding driven exclusively by environment variables.

No privileged credentials are hardcoded in source control. Configure optional
demo users via either:
- SEED_DEMO_USERS: JSON array of {"username", "password", "role"} objects
- Individual DEMO_<ROLE>_PASSWORD (and optional DEMO_<ROLE>_USERNAME) env vars
"""

import json
import os

from app.core.database import SessionLocal
from app.core.logging import logger
from app.crud.user import create_user, get_user_by_username
from app.rag.access_policy import normalize_role


_ENV_ROLE_ACCOUNTS = (
    ("DEMO_EMPLOYEE_USERNAME", "DEMO_EMPLOYEE_PASSWORD", "Bob", "employee"),
    (
        "DEMO_ENGINEERING_USERNAME",
        "DEMO_ENGINEERING_PASSWORD",
        "Tony",
        "engineering",
    ),
    ("DEMO_FINANCE_USERNAME", "DEMO_FINANCE_PASSWORD", "Sam", "finance"),
    ("DEMO_HR_USERNAME", "DEMO_HR_PASSWORD", "Natasha", "hr"),
    ("DEMO_MARKETING_USERNAME", "DEMO_MARKETING_PASSWORD", "Bruce", "marketing"),
    (
        "DEMO_EXECUTIVE_USERNAME",
        "DEMO_EXECUTIVE_PASSWORD",
        "Alice",
        "c-levelexecutives",
    ),
)


def _collect_configured_accounts() -> list[dict[str, str]]:
    accounts: list[dict[str, str]] = []

    raw_json = os.getenv("SEED_DEMO_USERS", "").strip()
    if raw_json:
        parsed = json.loads(raw_json)
        if not isinstance(parsed, list):
            raise ValueError("SEED_DEMO_USERS must be a JSON array.")
        for entry in parsed:
            username = str(entry.get("username", "")).strip()
            password = str(entry.get("password", ""))
            role = normalize_role(str(entry.get("role", "employee")))
            if username and password:
                accounts.append(
                    {"username": username, "password": password, "role": role}
                )

    for user_env, pass_env, default_user, role in _ENV_ROLE_ACCOUNTS:
        password = os.getenv(pass_env, "")
        if password:
            username = os.getenv(user_env, default_user).strip() or default_user
            accounts.append(
                {
                    "username": username,
                    "password": password,
                    "role": normalize_role(role),
                }
            )

    return accounts


def seed_users() -> int:
    """Idempotently create configured demo accounts; returns number created."""
    accounts = _collect_configured_accounts()
    if not accounts:
        logger.info("No demo seed accounts configured; skipping seeding.")
        return 0

    db = SessionLocal()
    created_count = 0
    try:
        for account in accounts:
            existing = get_user_by_username(db, account["username"])
            if existing is not None:
                continue
            create_user(
                db=db,
                username=account["username"],
                password=account["password"],
                role=account["role"],
            )
            created_count += 1
        logger.info(
            f"Idempotent user seeding complete (created={created_count})."
        )
        return created_count
    finally:
        db.close()


if __name__ == "__main__":
    seed_users()
