"""Integer credits and append-only ledger (ADR 0004). Deterministic — no floats."""

import uuid
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import CreditLedger, Workspace
from ..providers.registry import ModelSpec


def cost_credits(model: ModelSpec, input_tokens: int, output_tokens: int) -> int:
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("token counts must be non-negative")
    raw = (Decimal(input_tokens) * model.price_input + Decimal(output_tokens) * model.price_output) / 1000
    return int(raw.to_integral_value(rounding=ROUND_CEILING))


def estimate_credits(model: ModelSpec, input_tokens: int, max_output_tokens: int) -> int:
    """Upper-bound estimate used for the affordability check before calling a provider."""
    return cost_credits(model, input_tokens, max_output_tokens)


async def current_balance(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    total = await session.scalar(
        select(func.coalesce(func.sum(CreditLedger.credits_delta), 0)).where(CreditLedger.workspace_id == workspace_id)
    )
    return int(total or 0)


async def post_ledger(
    session: AsyncSession, workspace_id: uuid.UUID, event_type: str, delta: int, reference_id: str | None = None
) -> CreditLedger:
    """Append a ledger row. Caller owns the transaction. Balance never goes negative.

    Locks the workspace row (PostgreSQL) so concurrent charges serialise per workspace.
    """
    await session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    balance = await current_balance(session, workspace_id)
    new_balance = max(0, balance + delta)
    entry = CreditLedger(
        workspace_id=workspace_id,
        event_type=event_type,
        credits_delta=new_balance - balance,
        balance_after=new_balance,
        reference_id=reference_id,
    )
    session.add(entry)
    await session.flush()
    return entry
