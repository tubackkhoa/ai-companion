"""Structured JSON logging. Conversation content and audio are never logged by default."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from app.core.config import get_settings

_CONTENT_KEYS = {"content", "text", "transcript", "prompt", "message", "messages", "audio", "image"}


def _redact_content(_logger: Any, _method: str, event: dict[str, Any]) -> dict[str, Any]:
    if get_settings().log_content:
        return event
    for key in list(event.keys()):
        if key in _CONTENT_KEYS and key != "event":
            val = event[key]
            event[key] = f"<redacted len={len(val)}>" if isinstance(val, str | bytes | list) else "<redacted>"
    return event


def configure_logging(level: str | None = None) -> None:
    lvl = getattr(logging, (level or get_settings().log_level).upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=lvl, force=True)
    for noisy in ("httpx", "httpcore", "openai", "urllib3", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(max(lvl, logging.WARNING))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_content,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(lvl),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
