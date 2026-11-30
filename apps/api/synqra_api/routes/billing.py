"""Plans, checkout (Razorpay orders), verified idempotent webhooks, and a dev-only mock payment."""

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..billing.fulfil import fulfil
from ..billing.plans import catalogue
from ..billing.razorpay import create_order, extract_payment, provider_name, verify_webhook
from ..config import get_settings
from ..deps import ContextDep, SessionDep, require_role
from ..errors import APIError
from ..models import Payment, Subscription

router = APIRouter(prefix="/v1/billing", tags=["billing"])


@router.get("/plans")
async def plans() -> dict[str, Any]:
    c = catalogue()
    return {
        "currency": c["currency"],
        "plans": [{"id": k, **v} for k, v in c["plans"].items()],
        "topups": [{"id": k, **v} for k, v in c["topups"].items()],
        "provider": provider_name(),
    }


@router.get("/subscription")
async def subscription(session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    sub = await session.scalar(
        select(Subscription).where(Subscription.workspace_id == ctx.workspace.id, Subscription.status == "active")
    )
    pays = (
        await session.scalars(
            select(Payment).where(Payment.workspace_id == ctx.workspace.id).order_by(Payment.created_at.desc()).limit(20)
        )
    ).all()
    return {
        "plan_id": ctx.workspace.plan_id,
        "subscription": None
        if sub is None
        else {"plan_id": sub.plan_id, "status": sub.status, "period_end": sub.period_end},
        "payments": [
            {
                "id": p.id,
                "kind": p.kind,
                "item_id": p.item_id,
                "amount": p.amount,
                "currency": p.currency,
                "status": p.status,
                "created_at": p.created_at,
            }
            for p in pays
        ],
    }


class CheckoutIn(BaseModel):
    kind: Literal["plan", "topup"]
    item_id: str = Field(min_length=1, max_length=20)


@router.post("/checkout")
async def checkout(
    body: CheckoutIn,
    session: SessionDep,
    ctx: ContextDep,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=80)],
) -> dict[str, Any]:
    """Create a payment order. Prices and credits come from config — never from the client."""
    require_role(ctx, "owner")
    existing = await session.scalar(
        select(Payment).where(Payment.workspace_id == ctx.workspace.id, Payment.idempotency_key == idempotency_key)
    )
    if existing is None:
        c = catalogue()
        item = (c["plans"] if body.kind == "plan" else c["topups"]).get(body.item_id)
        if item is None or not item.get("price"):
            raise APIError(422, "invalid_item", "This item cannot be bought online. Contact sales for Enterprise.")
        credits = int(item["monthly_credits"] if body.kind == "plan" else item["credits"])
        order_id = await create_order(
            int(item["price"]),
            c["currency"],
            f"{ctx.workspace.id}",
            {"workspace_id": str(ctx.workspace.id), "kind": body.kind, "item": body.item_id},
        )
        existing = Payment(
            workspace_id=ctx.workspace.id,
            created_by=ctx.user.id,
            kind=body.kind,
            item_id=body.item_id,
            credits=credits,
            amount=int(item["price"]),
            currency=c["currency"],
            provider=provider_name(),
            provider_order_id=order_id,
            idempotency_key=idempotency_key,
        )
        session.add(existing)
        await session.commit()
    return {
        "payment_id": existing.id,
        "provider": existing.provider,
        "order_id": existing.provider_order_id,
        "amount": existing.amount,
        "currency": existing.currency,
        "status": existing.status,
        "key_id": get_settings().razorpay_key_id,
    }


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request, session: SessionDep, x_razorpay_signature: Annotated[str | None, Header()] = None
) -> dict[str, str]:
    raw = await request.body()
    if not verify_webhook(raw, x_razorpay_signature):
        raise APIError(400, "invalid_signature", "Webhook signature verification failed")
    found = extract_payment(json.loads(raw))
    if found:
        _, order_id, payment_id = found
        await fulfil(session, order_id, payment_id)
        await session.commit()
    return {"status": "ok"}


@router.post("/mock/complete/{order_id}")
async def mock_complete(order_id: str, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    """Local/dev only: simulate a successful payment when no payment provider is configured."""
    if get_settings().is_production or provider_name() != "mock":
        raise APIError(404, "not_found", "Not available")
    pay = await session.scalar(
        select(Payment).where(Payment.provider_order_id == order_id, Payment.workspace_id == ctx.workspace.id)
    )
    if pay is None:
        raise APIError(404, "not_found", "Order not found")
    done = await fulfil(session, order_id, f"pay_mock_{order_id[-8:]}")
    await session.commit()
    return {"fulfilled": done}
