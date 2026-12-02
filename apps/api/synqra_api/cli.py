"""Operator CLI: `python -m synqra_api.cli make-admin <email> | sweep | renew | live-smoke [max_output_tokens] | openapi`."""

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


async def live_smoke(max_tokens: int = 16) -> None:
    """Call every enabled model once with a tiny prompt to prove keys, model IDs and network egress work.
    Cost is bounded: one short prompt and at most `max_tokens` output tokens per model."""
    import time

    from .providers import ChatMessage, GenerateRequest, ProviderError, get_registry

    registry = get_registry()
    failures = 0
    for spec in registry.available():
        if spec.provider == "mock":
            continue
        started = time.monotonic()
        try:
            text = ""
            req = GenerateRequest(
                model_id=spec.id,
                messages=[ChatMessage("user", "Reply with the word OK.")],
                max_tokens=max(1, min(max_tokens, 64)),
            )
            async for chunk in registry.provider_for(spec).stream(req):
                text += chunk.text
            print(f"PASS {spec.id:40} {int((time.monotonic() - started) * 1000):>6} ms  {text.strip()[:30]!r}")
        except ProviderError as exc:
            failures += 1
            print(f"FAIL {spec.id:40} {exc}")
    if failures:
        raise SystemExit(f"{failures} model(s) failed")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "make-admin" and len(sys.argv) == 3:
        asyncio.run(make_admin(sys.argv[2]))
    elif cmd == "sweep":
        asyncio.run(run_job("retention.sweep", {}))
    elif cmd == "live-smoke":
        asyncio.run(live_smoke(int(sys.argv[2]) if len(sys.argv) > 2 else 16))
    elif cmd == "openapi":
        import json

        from .main import create_app

        print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))
    elif cmd == "renew":
        asyncio.run(run_job("billing.renew", {}))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
