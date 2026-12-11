"""Job queue facade. Production: arq on Redis. Tests: inline execution."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


class JobQueue(Protocol):
    async def enqueue(self, name: str, *, job_id: str | None = None, defer_s: float | None = None, **kwargs: Any) -> None: ...


class ArqQueue:
    def __init__(self) -> None:
        self._pool: ArqRedis | None = None
        self._lock = asyncio.Lock()

    async def _get(self) -> ArqRedis:
        async with self._lock:
            if self._pool is None:
                self._pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        return self._pool

    async def enqueue(self, name: str, *, job_id: str | None = None, defer_s: float | None = None, **kwargs: Any) -> None:
        try:
            pool = await self._get()
            await pool.enqueue_job(name, _job_id=job_id, _defer_by=defer_s, **kwargs)
        except Exception as e:  # noqa: BLE001 — never break a reply because the queue is down
            log.warning("enqueue_failed", job=name, error=type(e).__name__)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


class InlineQueue:
    """Runs jobs immediately in-process (tests / single-process dev without a worker)."""

    def __init__(self, run_deferred: bool = False) -> None:
        self.jobs: list[tuple[str, dict[str, Any]]] = []
        self.run_deferred = run_deferred

    async def enqueue(self, name: str, *, job_id: str | None = None, defer_s: float | None = None, **kwargs: Any) -> None:
        from app.workers import jobs

        self.jobs.append((name, kwargs))
        if defer_s and not self.run_deferred:
            return
        await getattr(jobs, name)({}, **kwargs)


_queue: JobQueue | None = None


def get_queue() -> JobQueue:
    global _queue
    if _queue is None:
        _queue = ArqQueue()
    return _queue


def set_queue(q: JobQueue | None) -> None:
    global _queue
    _queue = q
