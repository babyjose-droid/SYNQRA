"""Pilot onboarding: checklist, sample document, client events, product feedback, platform KPIs, API contract."""

import json
import pathlib

import httpx
from sqlalchemy import select, update

from synqra_api import db
from synqra_api.main import create_app
from synqra_api.models import ProductEvent, User

from .conftest import signup


async def _make_admin(email: str) -> None:
    async with db.session_scope() as s:
        await s.execute(update(User).where(User.email == email).values(is_platform_admin=True))
        await s.commit()


async def test_checklist_progresses_and_sample_loads(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    ob = (await client.get("/v1/onboarding", headers=s["headers"])).json()
    assert ob["show"] and ob["completed"] == 0 and [x["id"] for x in ob["steps"]] == ["chat", "file", "research"]

    r = await client.post("/v1/onboarding/sample", headers=s["headers"])
    assert r.status_code == 201 and r.json()["created"]
    again = await client.post("/v1/onboarding/sample", headers=s["headers"])
    assert again.json()["file_id"] == r.json()["file_id"] and not again.json()["created"]

    await client.post(
        "/v1/chat/completions",
        headers=s["headers"],
        json={"message": "What is the refund window?", "file_ids": [r.json()["file_id"]]},
    )
    ob = (await client.get("/v1/onboarding", headers=s["headers"])).json()
    done = {x["id"]: x["done"] for x in ob["steps"]}
    assert done == {"chat": True, "file": True, "research": False}

    assert (await client.post("/v1/events", headers=s["headers"], json={"name": "onboarding_dismissed"})).status_code == 202
    assert (await client.get("/v1/onboarding", headers=s["headers"])).json()["show"] is False


async def test_client_events_are_allow_listed_and_scrubbed(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    bad = await client.post("/v1/events", headers=s["headers"], json={"name": "signup"})
    assert bad.status_code == 422  # server-only event can't be forged by clients
    ok = await client.post(
        "/v1/events",
        headers=s["headers"],
        json={"name": "onboarding_step_clicked", "properties": {"step": "file", "email": "x@y.z"}},
    )
    assert ok.status_code == 202
    async with db.session_scope() as sess:
        ev = await sess.scalar(select(ProductEvent).where(ProductEvent.name == "onboarding_step_clicked"))
        assert ev is not None and ev.properties == {"step": "file"}


async def test_product_feedback_and_platform_views(client: httpx.AsyncClient) -> None:
    s = await signup(client, "pilot@example.com")
    r = await client.post(
        "/v1/feedback/product", headers=s["headers"], json={"kind": "idea", "text": "Please add WhatsApp", "page": "/files"}
    )
    assert r.status_code == 201
    # not a platform admin
    assert (await client.get("/v1/admin/platform/feedback", headers=s["headers"])).status_code == 403
    assert (await client.get("/v1/admin/platform/kpis", headers=s["headers"])).status_code == 403
    await _make_admin("pilot@example.com")
    me = (await client.get("/v1/me", headers=s["headers"])).json()
    assert me["is_platform_admin"] is True
    fb = (await client.get("/v1/admin/platform/feedback", headers=s["headers"])).json()
    assert fb[0]["text"] == "Please add WhatsApp" and fb[0]["user"] == "pilot@example.com"

    await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "Hello"})
    k = (await client.get("/v1/admin/platform/kpis", headers=s["headers"])).json()
    assert k["signups"] == 1 and k["activation_rate_pct"] == 100.0 and k["wau"] == 1
    assert k["funnel_users"]["signup"] == 1 and k["funnel_users"]["chat_completed"] == 1


def test_openapi_contract_is_published_and_current() -> None:
    path = pathlib.Path(__file__).parents[3] / "docs" / "openapi.json"
    current = json.loads(json.dumps(create_app().openapi(), sort_keys=True))
    assert path.exists(), "run: python -m synqra_api.cli openapi > ../../docs/openapi.json"
    published = json.loads(path.read_text())
    assert published == current, "API changed: regenerate docs/openapi.json (python -m synqra_api.cli openapi)"
