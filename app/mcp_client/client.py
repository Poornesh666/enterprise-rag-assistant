
import asyncio

import httpx2

from mcp import Client
from mcp.client.streamable_http import streamable_http_client


MCP_SERVER_URL = "http://127.0.0.1:8001/mcp"


async def main():
    # Get JWT securely without displaying it in the terminal.
    token = input("Enter your JWT access token: ").strip()

    if not token:
        print("A JWT access token is required.")
        return

    # Configure HTTP authentication.
    http_client = httpx2.AsyncClient(
        headers={
            "Authorization": f"Bearer {token}"
        },
        timeout=httpx2.Timeout(30, read=300),
    )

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

            # Ask the user for a search query.
            query = input("\nEnter your document search query: ").strip()

            if not query:
                print("Search query cannot be empty.")
                return

            # Invoke the document search tool.
            result = await client.call_tool(
                "search_internal_documents",
                {"query": query},
            )

            print("\nSearch results:")

            if result.is_error:
                print("MCP tool returned an error.")

            for content in result.content:
                if content.type == "text":
                    print(content.text)


if __name__ == "__main__":
    asyncio.run(main())
