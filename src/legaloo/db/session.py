"""Async SQLAlchemy engine (asyncpg driver), created lazily and reused on a warm instance."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..core.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def async_url(raw: str) -> URL:
    """`postgresql://...` (what Supabase hands out) -> `postgresql+asyncpg://...`.

    asyncpg takes `ssl=`, not libpq's `sslmode=`, so that query param is renamed.
    """
    url = make_url(raw).set(drivername="postgresql+asyncpg")
    if "sslmode" in url.query:
        query = dict(url.query)
        query["ssl"] = query.pop("sslmode")
        url = url.set(query=query)
    return url


# The Supabase transaction pooler (port 6543) can't keep prepared statements
# across transactions: turn off both caches and give every statement a unique
# name so two backends never collide.
POOLER_SAFE_CONNECT_ARGS: dict[str, Any] = {
    "statement_cache_size": 0,
    "prepared_statement_cache_size": 0,
    "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
}


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            async_url(get_settings().database_url),
            pool_size=4,
            max_overflow=0,
            pool_pre_ping=True,
            connect_args=POOLER_SAFE_CONNECT_ARGS,
        )
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmaker


@asynccontextmanager
async def transaction() -> AsyncIterator[AsyncSession]:
    """One session with an open transaction; commits on success, rolls back on error."""
    async with get_sessionmaker()() as s, s.begin():
        yield s


@asynccontextmanager
async def use(session: AsyncSession | None) -> AsyncIterator[AsyncSession]:
    """Reuse the caller's session (inside its transaction), or open a short-lived one.

    Lets a repository function run standalone or as part of a larger transaction.
    """
    if session is not None:
        yield session
    else:
        async with transaction() as s:
            yield s
