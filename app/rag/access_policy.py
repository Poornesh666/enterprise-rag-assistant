
ALLOWED_ROLES = {
    "c-levelexecutives",
    "employee",
    "engineering",
    "finance",
    "hr",
    "marketing",
    "general",
}


def normalize_role(role: str) -> str:
    """
    Normalize and validate a user's role.
    """
    role = role.strip().lower()

    if role not in ALLOWED_ROLES:
        raise ValueError(f"Unknown role: {role}")

    return role


def get_access_filter(role: str) -> dict | None:
    """
    Return the ChromaDB metadata filter for a role.

    None means unrestricted document access.
    """
    role = normalize_role(role)

    if role == "c-levelexecutives":
        return None

    if role == "employee":
        return {"category": "general"}

    return {"role": role}
