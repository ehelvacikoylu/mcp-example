import asyncio
from typing import Any, Dict, List

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from . import mcp_server
from .agent import run_agent
from .config import settings
from .db import get_session, init_db
from .rag import init_rag
from .services import fetch_last_logins, fetch_user_balance

app = FastAPI(title="LangGraph MCP Demo", version="0.1.0", debug=settings.api_debug)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AgentQuery(BaseModel):
    question: str


class RAGQuery(BaseModel):
    query: str
    limit: int = 4


@app.on_event("startup")
async def startup_event():
    await init_db(seed=True)
    await init_rag(seed=True)
    # fire-and-forget MCP server inside same container for demo convenience
    asyncio.create_task(
        mcp_server.mcp.run_sse_async()
    )


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/balance/{username}")
async def balance(username: str, session: AsyncSession = Depends(get_session)) -> Dict[str, Any]:
    balance_cents = await fetch_user_balance(username)
    if balance_cents is None:
        raise HTTPException(status_code=404, detail="user not found")
    return {"username": username, "balance_cents": balance_cents, "balance_usd": f"{balance_cents / 100:,.2f}"}


@app.get("/logins/{username}")
async def logins(username: str, limit: int = 5, session: AsyncSession = Depends(get_session)) -> Dict[str, Any]:
    events = await fetch_last_logins(username, limit)
    if not events:
        raise HTTPException(status_code=404, detail="no logins recorded")
    return {"username": username, "logins": events}


@app.post("/agent")
async def agent(query: AgentQuery) -> Dict[str, str]:
    reply = await run_agent(query.question)
    return {"answer": reply}


@app.post("/rag/search")
async def rag_search(query: RAGQuery) -> Dict[str, Any]:
    from .rag import rag_search as run_rag_search

    results = await run_rag_search(query=query.query, limit=query.limit)
    return {"query": query.query, "count": len(results), "results": results}


def run():
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    run()
