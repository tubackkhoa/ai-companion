"""Shared fixtures. Environment is forced to test settings BEFORE the app is imported."""

from __future__ import annotations

import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="companion-test-")
os.environ.update(
    {
        "APP_ENV": "test",
        "LLM_PROVIDER": "fake",
        "VISION_PROVIDER": "fake",
        "EMBEDDING_PROVIDER": "hash",
        "UPLOAD_DIR": os.path.join(_TMP, "uploads"),
        "LOG_LEVEL": "WARNING",
        "RATE_LIMIT_AUTH_PER_MIN": "1000",
        "RATE_LIMIT_MESSAGES_PER_MIN": "1000",
        "RATE_LIMIT_UPLOADS_PER_MIN": "1000",
    }
)
from app.core.config import get_settings  # noqa: E402

_s = get_settings()
os.environ["DATABASE_URL"] = _s.test_database_url
os.environ["REDIS_URL"] = _s.test_redis_url
get_settings.cache_clear()

import asyncio  # noqa: E402
import socket  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402


def _reachable(url: str, default_port: int) -> bool:
    u = urlparse(url.replace("+asyncpg", ""))
    try:
        with socket.create_connection((u.hostname or "localhost", u.port or default_port), timeout=0.5):
            return True
    except OSError:
        return False


INFRA_UP = _reachable(get_settings().database_url, 5432) and _reachable(get_settings().redis_url, 6379)


def pytest_collection_modifyitems(config, items):
    skip_infra = pytest.mark.skip(reason="Postgres/Redis not reachable (run `make infra`)")
    for item in items:
        if "integration" in item.keywords and not INFRA_UP:
            item.add_marker(skip_infra)


@pytest_asyncio.fixture(scope="session")
async def infra() -> AsyncIterator[None]:
    """Migrate the test database once per session and open shared clients."""
    from alembic import command
    from alembic.config import Config

    from app.core.logging import configure_logging
    from app.core.redis import close_redis, get_redis
    from app.database.session import dispose_engine, init_engine

    configure_logging("WARNING")
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = get_settings().database_url
    await asyncio.to_thread(command.upgrade, cfg, "head")
    init_engine(pool_size=5)
    await get_redis().flushdb()
    yield
    await close_redis()
    await dispose_engine()


@pytest_asyncio.fixture
async def clean_db(infra) -> AsyncIterator[None]:
    from sqlalchemy import text

    from app.core.redis import get_redis
    from app.database.session import get_engine

    async with get_engine().begin() as conn:
        await conn.execute(text("TRUNCATE users CASCADE"))
    await get_redis().flushdb()
    yield


@pytest_asyncio.fixture
async def providers(clean_db):
    """Fresh fakes per test, wired into every service singleton."""
    from app.services.companion.service import CompanionService, set_companion_service
    from app.services.memory.service import MemoryService, set_memory_service
    from app.services.providers.embeddings import HashEmbeddings
    from app.services.providers.factory import reset_providers, set_providers
    from app.services.providers.fake import FakeLLM, FakeVision
    from app.workers.queue import InlineQueue, set_queue

    llm, vision, emb = FakeLLM(), FakeVision(), HashEmbeddings(get_settings().embedding_dim)
    queue = InlineQueue()
    reset_providers()
    set_providers(llm=llm, vision=vision, embedder=emb)
    set_memory_service(MemoryService(llm=llm, embedder=emb))
    set_companion_service(CompanionService(llm=llm, queue=queue))
    set_queue(queue)
    yield {"llm": llm, "vision": vision, "embedder": emb, "queue": queue}
    from app.services.companion.service import drain_background

    await drain_background()
    set_companion_service(None)
    set_memory_service(None)
    set_queue(None)
    reset_providers()


@pytest_asyncio.fixture
async def app_client(providers) -> AsyncIterator[httpx.AsyncClient]:
    from app.main import create_app

    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def register(client: httpx.AsyncClient, email: str, password: str = "correct-horse-battery", name: str | None = None) -> dict:
    r = await client.post("/api/auth/register", json={"email": email, "password": password, "display_name": name})
    assert r.status_code == 201, r.text
    return r.json()


@pytest_asyncio.fixture
async def make_user(app_client, providers):
    """Factory returning an independent authenticated client (Bearer token) per user."""
    from app.main import create_app

    clients: list[httpx.AsyncClient] = []

    async def _make(email: str, name: str | None = None) -> httpx.AsyncClient:
        data = await register(app_client, email, name=name)
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()),
            base_url="http://test",
            headers={"Authorization": f"Bearer {data['access_token']}"},
        )
        c.user = data["user"]  # type: ignore[attr-defined]
        clients.append(c)
        return c

    yield _make
    for c in clients:
        await c.aclose()


def parse_sse(body: str) -> list[tuple[str, dict]]:
    import json

    events = []
    for block in body.strip().split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if ev:
            events.append((ev, data or {}))
    return events
