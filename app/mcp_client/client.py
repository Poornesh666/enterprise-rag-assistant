
import asyncio

import httpx2

from mcp import Client
from mcp.client.streamable_http import streamable_http_client


MCP_SERVER_URL = "http://127.0.0.1:8001/mcp"


async def main():
    token = input("Enter your JWT access token: ").strip()

    if not token:
        print("A JWT access token is required.")
        return

    http_client = httpx2.AsyncClient(
        headers={
            "Authorization": f"Bearer {token}"
        },
        timeout=httpx2.Timeout(30, read=300),
    )

    try:
        async with http_client:
            transport = streamable_http_client(
                url=MCP_SERVER_URL,
                http_client=http_client,
            )

            async with Client(transport) as client:

                print("\nConnected to MCP server!")

                # Discover available tools.
                tools_result = await client.list_tools()

                print("\nAvailable MCP tools:")

                for tool in tools_result.tools:
                    print(f"- {tool.name}: {tool.description}")

                # Get search query.
                query = input(
                    "\nEnter your document search query: "
                ).strip()

                if not query:
                    print("Search query cannot be empty.")
                    return

                # Invoke MCP tool.
                result = await client.call_tool(
                    "search_internal_documents",
                    {"query": query},
                )

                print("\n" + "=" * 55)

                if result.is_error:
                    print("TOOL EXECUTION FAILED")
                else:
                    print("SEARCH RESULTS")

                print("=" * 55)

                # Display response content.
                if not result.content:
                    print("The server returned an empty response.")

                for content in result.content:
                    if content.type == "text":
                        print(content.text)

                print("=" * 55)

    except Exception as exc:
        print(f"\nMCP client error: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
