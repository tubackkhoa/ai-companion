"""arq worker entry: `uv run arq app.workers.settings.WorkerSettings`."""

from __future__ import annotations

from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import dispose_engine, init_engine
from app.workers.jobs import analyze_turn, end_of_session, extract_memories


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    init_engine(pool_size=5)


async def shutdown(ctx: dict[str, Any]) -> None:
    await dispose_engine()


class WorkerSettings:
    functions = [extract_memories, analyze_turn, end_of_session]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 8
    job_timeout = 120
    keep_result = 60
