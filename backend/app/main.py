"""FastAPI application: `uv run uvicorn app.main:app --port 8000`."""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, conversations, health, images, livekit, memories, settings, speech, users
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.redis import close_redis
from app.database.session import dispose_engine, init_engine
from app.services.companion.service import drain_background

log = get_logger("api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    init_engine()
    s = get_settings()
    if not s.effective_llm_api_key and s.llm_provider != "fake":
        log.warning("llm_api_key_missing", hint="set DEEPSEEK_API_KEY in .env")
    yield
    await drain_background()
    await close_redis()
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="AI Companion API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs" if not s.is_production else None, openapi_url="/api/openapi.json")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[s.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        structlog.contextvars.bind_contextvars(request_id=rid)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers["x-request-id"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path not in ("/api/health",):
            log.info("http", method=request.method, path=request.url.path, status=response.status_code,
                     ms=round((time.perf_counter() - t0) * 1000, 1))
        return response

    for r in (health.router, auth.router, users.router, settings.router, conversations.router, memories.router,
              images.router, livekit.router, speech.router):
        app.include_router(r, prefix="/api")
    return app


app = create_app()
