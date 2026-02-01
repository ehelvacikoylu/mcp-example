import asyncio
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.sql import text

from .config import settings


def create_engine() -> AsyncEngine:
    """Create a lazy async SQLAlchemy engine."""
    return create_async_engine(settings.database_url, echo=False, pool_size=5, max_overflow=5)


engine: AsyncEngine = create_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def init_db(seed: bool = True) -> None:
    """Create tables and seed demo data using raw SQL for simplicity."""
    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS user_accounts (
            id SERIAL PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            balance_cents INTEGER NOT NULL DEFAULT 0
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS login_events (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
            logged_in_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    ]

    seed_statements = [
        """
        INSERT INTO user_accounts (username, balance_cents)
        VALUES ('alice', 125000), ('bob', 4200), ('charlie', 98900)
        ON CONFLICT (username) DO NOTHING;
        """,
        """
        INSERT INTO login_events (user_id, logged_in_at)
        SELECT id, NOW() - (INTERVAL '1 day' * (row_number() OVER ())) FROM user_accounts
        WHERE username IN ('alice','bob','charlie')
        ON CONFLICT DO NOTHING;
        """
    ]

    async with engine.begin() as conn:
        for statement in ddl_statements:
            await conn.execute(text(statement))
        if seed:
            for statement in seed_statements:
                await conn.execute(text(statement))


if __name__ == "__main__":
    asyncio.run(init_db())
