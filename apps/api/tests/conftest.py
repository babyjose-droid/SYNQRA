import os
import tempfile
from collections.abc import AsyncIterator
from typing import Any

os.environ["ENVIRONMENT"] = "test"
os.environ["JOB_MODE"] = "inline"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="synqra-files-")
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-chars-long"
# Empty values (not just unset) so a developer's apps/api/.env can never make tests call real, paid APIs.
for _k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY", "MODEL_PROVIDERS"):
    os.environ[_k] = ""

import httpx  # noqa: E402
import pytest  # noqa: E402

from synqra_api import db  # noqa: E402
from synqra_api.db import Base  # noqa: E402
from synqra_api.main import create_app  # noqa: E402
from synqra_api.ratelimit import reset_memory_limits  # noqa: E402

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")  # optional: a migrated PostgreSQL, non-superuser role


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    if TEST_DATABASE_URL:
        # Run the suite against PostgreSQL with row-level security enforced (CI). Tables are emptied per test.
        from sqlalchemy import text

        engine = db.init_engine(TEST_DATABASE_URL)
        async with engine.begin() as conn:
            names = ", ".join(t.name for t in Base.metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE {names} CASCADE"))
        reset_memory_limits()
        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        await engine.dispose()
        return
    with tempfile.TemporaryDirectory() as d:
        engine = db.init_engine(f"sqlite+aiosqlite:///{d}/test.db")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        reset_memory_limits()
        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        await engine.dispose()


async def signup(client: httpx.AsyncClient, email: str = "a@example.com") -> dict[str, Any]:
    r = await client.post("/v1/auth/signup", json={"email": email, "password": "correct-horse-1", "display_name": "A"})
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
    return data


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    import json

    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines["event"], json.loads(lines["data"])))
    return out


async def upgrade(client: httpx.AsyncClient, headers: dict[str, str], plan: str = "power") -> None:
    import uuid as _uuid

    r = await client.post(
        "/v1/billing/checkout",
        headers={**headers, "Idempotency-Key": _uuid.uuid4().hex},
        json={"kind": "plan", "item_id": plan},
    )
    assert r.status_code == 200, r.text
    done = await client.post(f"/v1/billing/mock/complete/{r.json()['order_id']}", headers=headers)
    assert done.json()["fulfilled"] is True
