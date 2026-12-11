"""Companion tools (function calling). Executed server-side, scoped to the current user."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.database.session import session_scope
from app.services.memory.service import MemoryService
from app.services.providers.base import ToolCall, ToolSpec

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="search_memory",
        description="Search long-term memories about the user (past conversations, facts, events, preferences).",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look for, in any language"}},
            "required": ["query"],
        },
    ),
    ToolSpec(
        name="remember",
        description="Save something the user EXPLICITLY asked you to remember.",
        parameters={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Self-contained statement, in the user's language"},
                "kind": {"type": "string", "enum": ["episodic", "semantic", "profile"]},
            },
            "required": ["content"],
        },
    ),
    ToolSpec(
        name="get_current_datetime",
        description="Get the current date and time in the user's timezone.",
        parameters={"type": "object", "properties": {}},
    ),
]


@dataclass(slots=True)
class ToolContext:
    user_id: uuid.UUID
    conversation_id: uuid.UUID
    timezone: str | None
    memory: MemoryService
    memory_enabled: bool = True


async def execute_tool(call: ToolCall, ctx: ToolContext) -> dict[str, Any]:
    try:
        if call.name == "search_memory":
            if not ctx.memory_enabled:
                return {"results": [], "note": "memory is disabled by the user"}
            q = str(call.arguments.get("query", ""))[:500]
            async with session_scope() as db:
                hits = await ctx.memory.retrieve(db, ctx.user_id, q, top_k=8)
            return {
                "results": [
                    {
                        "content": h.memory.content,
                        "kind": h.memory.kind,
                        "date": (h.memory.event_at or h.memory.updated_at).date().isoformat(),
                        "confidence": round(h.memory.confidence, 2),
                    }
                    for h in hits
                ]
            }
        if call.name == "remember":
            if not ctx.memory_enabled:
                return {"ok": False, "note": "memory is disabled by the user"}
            content = str(call.arguments.get("content", "")).strip()[:1000]
            kind = call.arguments.get("kind") or "semantic"
            if kind not in ("episodic", "semantic", "profile") or not content:
                return {"ok": False, "error": "invalid arguments"}
            async with session_scope() as db:
                m = await ctx.memory.create_memory(
                    db, ctx.user_id, content=content, kind=kind, source="tool", conversation_id=ctx.conversation_id, importance=0.7
                )
            return {"ok": True, "id": str(m.id)}
        if call.name == "get_current_datetime":
            try:
                tz = ZoneInfo(ctx.timezone or "Asia/Ho_Chi_Minh")
            except ZoneInfoNotFoundError:
                tz = ZoneInfo("Asia/Ho_Chi_Minh")
            now = datetime.now(UTC).astimezone(tz)
            return {"datetime": now.isoformat(), "weekday": now.strftime("%A"), "timezone": str(tz)}
        return {"error": f"unknown tool {call.name}"}
    except Exception as e:  # noqa: BLE001 — tool failures are reported to the model, not raised
        return {"error": type(e).__name__}


def tool_result_json(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False)
