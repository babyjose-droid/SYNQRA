from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import text

from .. import __version__
from ..config import get_settings
from ..deps import SessionDep
from ..routing import health as provider_health

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness: the process is up (used by the load balancer; no dependencies, so a DB blip doesn't drain tasks)."""
    return {"status": "ok", "version": __version__}


@router.get("/health/ready")
async def ready(session: SessionDep, response: Response) -> dict[str, Any]:
    """Readiness: database and cache reachable. For deploy smoke tests and alarms."""
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001 - report, don't raise
        checks["database"] = "error"
    redis_url = get_settings().redis_url
    if redis_url:
        try:
            from redis.asyncio import from_url

            r = from_url(redis_url, socket_connect_timeout=2)
            await r.ping()
            await r.aclose()
            checks["cache"] = "ok"
        except Exception:  # noqa: BLE001
            checks["cache"] = "error"
    ok = all(v == "ok" for v in checks.values())
    if not ok:
        response.status_code = 503
    return {
        "status": "ok" if ok else "degraded",
        "version": __version__,
        "checks": checks,
        "providers_cooling_down": sorted(p for p in provider_health.status() if provider_health.is_open(p)),
    }
