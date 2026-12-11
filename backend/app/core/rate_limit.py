"""Redis fixed-window rate limiting, used as a FastAPI dependency."""

from __future__ import annotations

import time
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)


async def hit(key: str, limit: int, window_s: int = 60) -> tuple[bool, int]:
    bucket = int(time.time() // window_s)
    rkey = f"rl:{key}:{bucket}"
    r = get_redis()
    async with r.pipeline(transaction=True) as p:
        p.incr(rkey)
        p.expire(rkey, window_s + 1)
        count, _ = await p.execute()
    return count <= limit, max(0, limit - count)


def rate_limit(scope: str, limit_getter: Callable[[], int], window_s: int = 60):
    async def dependency(request: Request) -> None:
        user = getattr(request.state, "user_id", None)
        ident = str(user) if user else (request.client.host if request.client else "anon")
        try:
            ok, _ = await hit(f"{scope}:{ident}", limit_getter(), window_s)
        except Exception:  # noqa: BLE001 — fail open if Redis is down; log it
            log.warning("rate_limit_unavailable", scope=scope)
            return
        if not ok:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, slow down a little.")

    return dependency
