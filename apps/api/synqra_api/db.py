import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import Connection, event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session

from .config import get_settings


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def init_engine(url: str | None = None) -> AsyncEngine:
    global _engine, _sessionmaker
    _engine = create_async_engine(url or get_settings().database_url, pool_pre_ping=True)
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    return _engine or init_engine()


async def get_session() -> AsyncIterator[AsyncSession]:
    if _sessionmaker is None:
        init_engine()
    assert _sessionmaker is not None
    async with _sessionmaker() as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """A standalone session for work that outlives the request handler (e.g. SSE streams)."""
    if _sessionmaker is None:
        init_engine()
    assert _sessionmaker is not None
    async with _sessionmaker() as session:
        yield session


# ---- Row-level security (PostgreSQL) ----
# Tenant tables carry a FORCE'd RLS policy keyed on the transaction-local setting app.workspace_id.
# Once a request has a verified workspace context, every transaction is pinned to that workspace, so a
# missing WHERE clause can't read or write another tenant's rows. Work with no bound workspace
# (auth, webhooks, workers, platform admin) is unrestricted at the database layer and relies on
# explicit filters, as before.
_WS_KEY = "rls_workspace_id"


def _pin(session: Session, conn: Connection) -> None:
    ws = session.info.get(_WS_KEY)
    if ws is not None and conn.dialect.name == "postgresql":
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})


@event.listens_for(Session, "after_begin")
def _after_begin(session: Session, transaction: Any, connection: Connection) -> None:
    _pin(session, connection)


async def bind_workspace(session: AsyncSession, workspace_id: uuid.UUID | None) -> None:
    """Pin (or unpin, with None) this session's transactions to one workspace."""
    session.sync_session.info[_WS_KEY] = workspace_id
    if session.in_transaction():
        conn = await session.connection()
        if conn.dialect.name == "postgresql":
            await conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace_id or "")})
