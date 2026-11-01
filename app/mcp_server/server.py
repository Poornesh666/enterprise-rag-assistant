
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.tools.base import ToolError

from app.core.database import SessionLocal
from app.core.security import verify_access_token
from app.models.users import User
from app.rag.retriever import retrieve_documents


mcp = MCPServer(
    name="FinSolve Enterprise RAG MCP Server",
    instructions=(
        "Provides secure, role-aware search over "
        "FinSolve Technologies internal documents."
    ),
)


def authenticate_request(ctx: Context) -> str:
    """
    Validate the JWT and retrieve the user's current database role.
    """

    headers = ctx.headers or {}

    # HTTP header names are case-insensitive.
    authorization = next(
        (
            value
            for key, value in headers.items()
            if key.lower() == "authorization"
        ),
        "",
    )

    # Validate the Bearer authentication scheme.
    if not authorization.lower().startswith("bearer "):
        raise ToolError("Missing or invalid authorization header.")

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise ToolError("Missing access token.")

    # Validate JWT signature and expiration.
    user_data = verify_access_token(token)

    if user_data is None:
        raise ToolError("Invalid or expired access token.")

    # Retrieve the current role from the database.
    db = SessionLocal()

    try:
        user = (
            db.query(User)
            .filter(User.username == user_data["username"])
            .first()
        )

        if user is None:
            raise ToolError("Authenticated user does not exist.")

        return user.role

    finally:
        db.close()


@mcp.tool()
def search_internal_documents(
    query: str,
    ctx: Context,
) -> str:
    """
    Search internal FinSolve documents using the authenticated
    user's current role and document access permissions.
    """

    if not query or not query.strip():
        raise ToolError("Search query cannot be empty.")

    role = authenticate_request(ctx)

    documents = retrieve_documents(
        query=query.strip(),
        role=role,
    )

    if not documents:
        return "No authorized documents found for this query."

    results = []

    for index, document in enumerate(documents, start=1):
        source = document.metadata.get("source", "Unknown source")

        results.append(
            f"Document {index}\n"
            f"Source: {source}\n"
            f"Content: {document.page_content}"
        )

    return "\n\n".join(results)


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=8001,
    )
