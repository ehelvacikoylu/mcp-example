"""
Minimal MCP server exposing two tools backed by Postgres.

Tools:
- get_user_balance(username): returns balance in dollars and cents.
- get_last_logins(username, limit): returns recent login timestamps.
"""
import asyncio
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP

from .config import settings
from .db import init_db
from .rag import init_rag, rag_search
from .services import fetch_last_logins, fetch_user_balance

mcp = FastMCP(
    "ledger-mcp",
    host=settings.mcp_host,
    port=settings.mcp_port,
)


@mcp.tool()
async def get_user_balance(username: str) -> Dict[str, Any]:
    balance_cents = await fetch_user_balance(username)
    if balance_cents is None:
        return {"found": False, "message": f"user '{username}' not found"}
    dollars = balance_cents / 100
    return {"found": True, "username": username, "balance_cents": balance_cents, "balance_usd": f"{dollars:,.2f}"}


@mcp.tool()
async def get_last_logins(username: str, limit: int = 5) -> Dict[str, Any]:
    events: List[str] = await fetch_last_logins(username, limit=limit)
    if not events:
        return {"found": False, "message": f"no logins for '{username}'"}
    return {"found": True, "username": username, "logins": events}


@mcp.tool()
async def rag_search_policy(query: str, limit: int = 4) -> Dict[str, Any]:
    """
    Search internal policy and troubleshooting documents for relevant context.
    Use this tool when the answer needs policy or system knowledge not in user account data.
    """
    items = await rag_search(query=query, limit=limit)
    return {"found": bool(items), "query": query, "results": items}


async def main() -> None:
    # Ensure schema + seed data on startup
    await init_db(seed=True)
    await init_rag(seed=True)
    await mcp.run_sse_async()


if __name__ == "__main__":
    asyncio.run(main())
