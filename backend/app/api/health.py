from __future__ import annotations

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import get_settings
from app.core.redis import get_redis
from app.database.session import get_engine

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready() -> dict:
    s = get_settings()
    checks: dict[str, str] = {}
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("select 1"))
        checks["database"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["database"] = f"error: {type(e).__name__}"
    try:
        await get_redis().ping()
        checks["redis"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["redis"] = f"error: {type(e).__name__}"
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            r = await c.get(f"{s.inference_url}/health")
            checks["inference"] = "ok" if r.status_code == 200 else f"status {r.status_code}"
    except httpx.HTTPError as e:
        checks["inference"] = f"unreachable: {type(e).__name__}"
    checks["llm_key"] = "configured" if s.effective_llm_api_key else "missing"
    critical_ok = checks["database"] == "ok" and checks["redis"] == "ok"
    return {"status": "ok" if critical_ok else "degraded", "checks": checks}
