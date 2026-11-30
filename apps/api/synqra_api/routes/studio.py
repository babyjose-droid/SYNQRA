"""Studio: document exports and image generation, stored as workspace assets."""

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..billing import current_balance, post_ledger
from ..billing.plans import check_member_cap, require_feature
from ..deps import ContextDep, SessionDep, require_role
from ..errors import APIError
from ..models import Asset, UsageEvent
from ..providers.base import ProviderError
from ..ratelimit import check_rate_limit
from ..storage import get_storage
from ..studio.exports import MIME, export
from ..studio.images import available_images, generate_image, pick

router = APIRouter(prefix="/v1/studio", tags=["studio"])


def _asset_out(a: Asset) -> dict[str, Any]:
    return {
        "id": a.id,
        "kind": a.kind,
        "name": a.name,
        "mime_type": a.mime_type,
        "prompt": a.prompt,
        "provider": a.provider,
        "size_bytes": a.size_bytes,
        "created_at": a.created_at,
    }


class ExportIn(BaseModel):
    format: Literal["md", "docx", "pptx", "xlsx", "pdf"]
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=200_000)
    save: bool = False


@router.post("/export", response_model=None)
async def export_document(body: ExportIn, session: SessionDep, ctx: ContextDep) -> Response | dict[str, Any]:
    data = export(body.format, body.title, body.content)
    name = f"{re.sub(r'[^A-Za-z0-9]+', '_', body.title)[:60].strip('_') or 'document'}.{body.format}"
    if not body.save:
        return Response(
            data, media_type=MIME[body.format], headers={"Content-Disposition": f'attachment; filename="{name}"'}
        )
    require_role(ctx, "owner", "admin", "member")
    a = Asset(
        workspace_id=ctx.workspace.id,
        created_by=ctx.user.id,
        kind="document",
        name=name,
        mime_type=MIME[body.format],
        storage_key="",
        size_bytes=len(data),
    )
    session.add(a)
    await session.flush()
    a.storage_key = f"ws/{ctx.workspace.id}/assets/{a.id}/{name}"
    await get_storage().put(a.storage_key, data, a.mime_type)
    await session.commit()
    return _asset_out(a)


@router.get("/image-models")
async def image_models() -> list[dict[str, Any]]:
    return [{"id": m.id, "provider": m.provider, "credits_per_image": m.price} for m in available_images()]


class ImageIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    size: Literal[512, 1024] = 1024
    model_id: str | None = None


@router.post("/images", status_code=201)
async def create_image(body: ImageIn, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin", "member")
    require_feature(ctx.workspace.plan_id, "images")
    await check_member_cap(session, ctx.workspace.id, ctx.user.id)
    await check_rate_limit(f"image:{ctx.user.id}", limit=10)
    try:
        spec = pick(body.model_id)
    except LookupError as exc:
        raise APIError(422, "no_eligible_model", str(exc)) from exc
    if await current_balance(session, ctx.workspace.id) < spec.price:
        raise APIError(402, "insufficient_credits", f"An image costs {spec.price} credits")
    try:
        img = await generate_image(spec, body.prompt, body.size)
    except ProviderError as exc:
        raise APIError(502 if exc.retryable else 422, "provider_error", exc.message) from exc
    ext = "svg" if img.mime == "image/svg+xml" else "png"
    a = Asset(
        workspace_id=ctx.workspace.id,
        created_by=ctx.user.id,
        kind="image",
        name=f"image.{ext}",
        mime_type=img.mime,
        storage_key="",
        prompt=body.prompt,
        provider=spec.provider,
        size_bytes=len(img.data),
    )
    session.add(a)
    await session.flush()
    a.name = f"image-{str(a.id)[:8]}.{ext}"
    a.storage_key = f"ws/{ctx.workspace.id}/assets/{a.id}/{a.name}"
    await get_storage().put(a.storage_key, img.data, img.mime)
    ev = UsageEvent(
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id,
        conversation_id=None,
        provider=spec.provider,
        model_id=spec.id,
        intent="image",
        input_tokens=0,
        output_tokens=0,
        credits=spec.price,
        latency_ms=0,
        outcome="ok",
    )
    session.add(ev)
    await session.flush()
    await post_ledger(session, ctx.workspace.id, "debit", -spec.price, reference_id=f"usage:{ev.id}")
    await session.commit()
    return _asset_out(a)


@router.get("/assets")
async def list_assets(session: SessionDep, ctx: ContextDep) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(Asset).where(Asset.workspace_id == ctx.workspace.id).order_by(Asset.created_at.desc()).limit(100)
    )
    return [_asset_out(a) for a in rows.all()]


@router.get("/assets/{asset_id}/content")
async def asset_content(asset_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> Response:
    a = await session.scalar(select(Asset).where(Asset.id == asset_id, Asset.workspace_id == ctx.workspace.id))
    if a is None:
        raise APIError(404, "not_found", "Asset not found")
    data = await get_storage().get(a.storage_key)
    headers = {"Content-Disposition": f'inline; filename="{a.name}"', "X-Content-Type-Options": "nosniff"}
    if a.mime_type == "image/svg+xml":
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    return Response(data, media_type=a.mime_type, headers=headers)
