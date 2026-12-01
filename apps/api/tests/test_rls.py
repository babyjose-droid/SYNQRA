"""Row-level security. The policy test needs a migrated PostgreSQL database (CI provides one) and runs as a
non-superuser role, because superusers bypass RLS. Set RLS_ADMIN_URL to a superuser asyncpg URL to run it."""

import importlib.util
import os
import pathlib
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from synqra_api.db import Base, bind_workspace
from synqra_api.models import Conversation

ADMIN_URL = os.environ.get("RLS_ADMIN_URL")
_VERSIONS = pathlib.Path(__file__).parents[1] / "alembic" / "versions"


def _policy_tables() -> set[str]:
    """Tables given an RLS policy by any migration (each declares TENANT_TABLES / NULLABLE_TENANT_TABLES)."""
    out: set[str] = set()
    for path in sorted(_VERSIONS.glob("*.py")):
        spec = importlib.util.spec_from_file_location(f"mig_{path.stem}", path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out |= set(getattr(mod, "TENANT_TABLES", [])) | set(getattr(mod, "NULLABLE_TENANT_TABLES", []))
    return out


def test_every_tenant_table_has_a_policy() -> None:
    covered = _policy_tables()
    tenant = {t.name for t in Base.metadata.sorted_tables if "workspace_id" in t.c}
    assert tenant == covered, f"add RLS for: {tenant - covered}; stale: {covered - tenant}"


@pytest.mark.skipif(not ADMIN_URL, reason="needs RLS_ADMIN_URL (migrated PostgreSQL)")
async def test_postgres_policies_isolate_tenants() -> None:
    assert ADMIN_URL
    admin = create_async_engine(ADMIN_URL)
    async with admin.begin() as c:
        await c.execute(
            text(
                "DO $$ BEGIN CREATE ROLE synqra_rls_test LOGIN PASSWORD 'rls'; "
                "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
            )
        )
        await c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO synqra_rls_test"))
        ids = {k: uuid.uuid4() for k in ("u", "a", "b")}
        await c.execute(
            text(
                "INSERT INTO users (id, email, password_hash, display_name, is_platform_admin, status, created_at) "
                "VALUES (:u, :e, 'x', 'T', false, 'active', now())"
            ),
            {"u": ids["u"], "e": f"{ids['u']}@t.io"},
        )
        for k in ("a", "b"):
            await c.execute(
                text(
                    "INSERT INTO workspaces (id, name, type, owner_user_id, plan_id, status, created_at) "
                    "VALUES (:w, :n, 'team', :u, 'free', 'active', now())"
                ),
                {"w": ids[k], "n": k, "u": ids["u"]},
            )
            await c.execute(
                text(
                    "INSERT INTO conversations (id, workspace_id, created_by, title, mode, created_at) "
                    "VALUES (:id, :w, :u, :t, 'chat', now())"
                ),
                {"id": uuid.uuid4(), "w": ids[k], "u": ids["u"], "t": f"conv-{k}"},
            )
    await admin.dispose()

    app_url = ADMIN_URL.replace("//" + ADMIN_URL.split("//", 1)[1].split("@", 1)[0] + "@", "//synqra_rls_test:rls@")
    engine = create_async_engine(app_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as s:
            await bind_workspace(s, ids["a"])
            rows = (await s.scalars(select(Conversation).where(Conversation.created_by == ids["u"]))).all()
            assert [r.title for r in rows] == ["conv-a"]  # B's row is invisible even with no workspace filter
            await s.commit()
            # still pinned in the next transaction
            rows = (await s.scalars(select(Conversation).where(Conversation.created_by == ids["u"]))).all()
            assert [r.title for r in rows] == ["conv-a"]
            s.add(Conversation(workspace_id=ids["b"], created_by=ids["u"], title="sneaky", mode="chat"))
            with pytest.raises(DBAPIError):
                await s.flush()
            await s.rollback()
        async with maker() as s:  # unbound (workers, auth) sees both
            rows = (await s.scalars(select(Conversation).where(Conversation.created_by == ids["u"]))).all()
            assert sorted(r.title for r in rows) == ["conv-a", "conv-b"]
    finally:
        await engine.dispose()
