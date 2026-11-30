from fastapi import APIRouter
from sqlalchemy import select

from ..billing import current_balance
from ..deps import ContextDep, SessionDep
from ..models import CreditLedger, UsageEvent
from ..schemas import LedgerOut, UsageEventOut, UsageOut

router = APIRouter(prefix="/v1", tags=["usage"])


@router.get("/usage", response_model=UsageOut)
async def usage(session: SessionDep, ctx: ContextDep) -> UsageOut:
    ws = ctx.workspace.id
    events = await session.scalars(
        select(UsageEvent).where(UsageEvent.workspace_id == ws).order_by(UsageEvent.created_at.desc()).limit(50)
    )
    ledger = await session.scalars(
        select(CreditLedger).where(CreditLedger.workspace_id == ws).order_by(CreditLedger.created_at.desc()).limit(50)
    )
    return UsageOut(
        workspace_id=ws,
        plan_id=ctx.workspace.plan_id,
        balance=await current_balance(session, ws),
        events=[UsageEventOut.model_validate(e) for e in events.all()],
        ledger=[LedgerOut.model_validate(e) for e in ledger.all()],
    )
