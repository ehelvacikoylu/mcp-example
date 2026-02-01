from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.engine import Result
from sqlalchemy.sql import text

from .db import SessionLocal


async def fetch_user_balance(username: str) -> Optional[int]:
    """Return balance in cents for the user, or None if not found."""
    query = text("SELECT balance_cents FROM user_accounts WHERE LOWER(username) = LOWER(:username) LIMIT 1")
    async with SessionLocal() as session:
        result: Result = await session.execute(query, {"username": username})
        row = result.first()
        return row[0] if row else None


async def fetch_last_logins(username: str, limit: int = 5) -> List[str]:
    """Return ISO timestamps of the latest login events for a user."""
    query = text(
        """
        SELECT le.logged_in_at
        FROM login_events le
        JOIN user_accounts ua ON ua.id = le.user_id
        WHERE LOWER(ua.username) = LOWER(:username)
        ORDER BY le.logged_in_at DESC
        LIMIT :limit
        """
    )
    async with SessionLocal() as session:
        result: Result = await session.execute(query, {"username": username, "limit": limit})
        return [row[0].isoformat() for row in result.fetchall()]
