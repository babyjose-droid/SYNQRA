"""Idempotent fulfilment of paid orders: plan activation or top-up credits."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..analytics import track
from ..models import AuditLog, Payment, Subscription, Workspace, utcnow
from .credits import post_ledger


async def fulfil(session: AsyncSession, order_id: str, payment_id: str) -> bool:
    """Mark the order paid and grant what was bought. Returns False if already fulfilled or unknown."""
    pay = await session.scalar(select(Payment).where(Payment.provider_order_id == order_id).with_for_update())
    if pay is None or pay.status == "paid":
        return False
    pay.status, pay.provider_payment_id = "paid", payment_id
    if pay.kind == "plan":
        ws = await session.get(Workspace, pay.workspace_id)
        assert ws is not None
        now = utcnow()
        for sub in (
            await session.scalars(
                select(Subscription).where(Subscription.workspace_id == ws.id, Subscription.status == "active")
            )
        ).all():
            sub.status = "cancelled"
        session.add(
            Subscription(
                workspace_id=ws.id,
                plan_id=pay.item_id,
                status="active",
                billing_provider=pay.provider,
                period_start=now,
                period_end=now + timedelta(days=30),
            )
        )
        ws.plan_id = pay.item_id
    await post_ledger(
        session, pay.workspace_id, "topup" if pay.kind == "topup" else "grant", pay.credits, reference_id=f"payment:{pay.id}"
    )
    track(session, "payment_captured", pay.workspace_id, pay.created_by, kind=pay.kind, plan=pay.item_id)
    session.add(
        AuditLog(
            workspace_id=pay.workspace_id,
            actor_id=pay.created_by,
            action="billing.paid",
            resource_type="payment",
            resource_id=str(pay.id),
            metadata_json={"kind": pay.kind, "item": pay.item_id, "amount": pay.amount},
        )
    )
    return True


async def renew_due(session: AsyncSession) -> int:
    """Monthly plan credit grants for active subscriptions whose period ended (run daily by the scheduler).
    Paid renewal charging is handled by the payment provider's subscription webhooks before launch."""
    from .plans import plan

    now, n = utcnow(), 0
    subs = (
        await session.scalars(select(Subscription).where(Subscription.status == "active", Subscription.period_end <= now))
    ).all()
    for sub in subs:
        p = plan(sub.plan_id)
        sub.period_start, sub.period_end = sub.period_end, sub.period_end + timedelta(days=30)
        if p.get("monthly_credits"):
            await post_ledger(
                session,
                sub.workspace_id,
                "grant",
                int(p["monthly_credits"]),
                reference_id=f"renewal:{sub.id}:{sub.period_start.date()}",
            )
        n += 1
    return n
