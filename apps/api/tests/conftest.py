import os
import tempfile
from collections.abc import AsyncIterator
from typing import Any

os.environ["ENVIRONMENT"] = "test"
os.environ["JOB_MODE"] = "inline"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="synqra-files-")
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-chars-long"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("GEMINI_API_KEY", None)

import httpx  # noqa: E402
import pytest  # noqa: E402

from synqra_api import db  # noqa: E402
from synqra_api.db import Base  # noqa: E402
from synqra_api.main import create_app  # noqa: E402
from synqra_api.ratelimit import reset_memory_limits  # noqa: E402


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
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
