import asyncio

from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from synqra_api import models  # noqa: F401  (register tables)
from synqra_api.config import get_settings
from synqra_api.db import Base

target_metadata = Base.metadata


def run_offline() -> None:
    context.configure(url=get_settings().database_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _compare_type(ctx, inspected_column, metadata_column, inspected_type, metadata_type):  # type: ignore[no-untyped-def]
    from synqra_api.models import EmbeddingVector

    if isinstance(metadata_column.type, EmbeddingVector):
        return False  # pgvector column; rendered as JSON only for SQLite tests
    return None


def _run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=_compare_type)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(get_settings().database_url)
    async with engine.connect() as conn:
        await conn.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
