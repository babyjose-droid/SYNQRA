"""Operator CLI: `python -m synqra_api.cli make-admin <email> | sweep | renew`."""

import asyncio
import sys

from sqlalchemy import select

from . import handlers  # noqa: F401
from .db import session_scope
from .jobs import run_job
from .models import User


async def make_admin(email: str) -> None:
    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            raise SystemExit(f"No user {email}")
        user.is_platform_admin = True
        await s.commit()
    print(f"{email} is now a platform admin")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make-admin" and len(sys.argv) == 3:
        asyncio.run(make_admin(sys.argv[2]))
    elif cmd == "sweep":
        asyncio.run(run_job("retention.sweep", {}))
    elif cmd == "renew":
        asyncio.run(run_job("billing.renew", {}))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
