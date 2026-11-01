
from mcp.server import MCPServer
from mcp.server.mcpserver import Context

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
    authorization = headers.get("authorization", "")

    if not authorization.startswith("Bearer "):
        raise ValueError("Missing or invalid authorization header.")

    token = authorization.split(" ", 1)[1].strip()

    user_data = verify_access_token(token)

    if user_data is None:
        raise ValueError("Invalid or expired access token.")

    db = SessionLocal()

    try:
        user = (
            db.query(User)
            .filter(User.username == user_data["username"])
            .first()
        )

        if user is None:
            raise ValueError("Authenticated user does not exist.")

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

    if not query.strip():
        raise ValueError("Search query cannot be empty.")

    role = authenticate_request(ctx)

    documents = retrieve_documents(
        query=query,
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
