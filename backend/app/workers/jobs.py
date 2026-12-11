"""Background jobs. Nothing here is on the response path."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.logging import get_logger
from app.database.session import session_scope
from app.models import Conversation
from app.repositories.conversations import count_user_messages
from app.services.memory import working_memory
from app.services.memory.service import get_memory_service
from app.services.providers.base import ChatMessage
from app.services.providers.factory import get_llm

log = get_logger(__name__)


async def extract_memories(ctx: dict[str, Any], *, user_id: str, conversation_id: str, expected_user_turns: int | None = None, force: bool = False) -> dict[str, int]:
    uid, cid = uuid.UUID(user_id), uuid.UUID(conversation_id)
    if expected_user_turns is not None and not force:
        # Idle-debounce: skip if the user kept talking; a later job will cover it.
        async with session_scope() as db:
            if await count_user_messages(db, uid, cid) != expected_user_turns:
                return {"skipped": 1}
    report = await get_memory_service().consolidate_conversation(uid, cid, force=force)
    return {"inserted": report.inserted, "merged": report.merged, "superseded": report.superseded}


class TurnAnalysis(BaseModel):
    topic: str = Field(default="", description="Current topic in a few words, in the conversation language")
    intent: Literal["chat", "venting", "asking_advice", "asking_info", "planning", "sharing_news", "task", "other"] = "chat"
    emotion: Literal["neutral", "happy", "excited", "grateful", "sad", "stressed", "anxious", "tired", "angry", "confused"] = "neutral"
    emotion_intensity: float = Field(default=0.0, ge=0, le=1)
    unresolved: list[str] = Field(default_factory=list, description="Open questions/issues the user raised that are not yet resolved (max 3)")
    title: str = Field(default="", description="Short conversation title (≤6 words), in the conversation language")


ANALYZE_PROMPT = """Analyze the latest state of this conversation between a USER and an AI companion.
Return json with: topic, intent, emotion (of the USER), emotion_intensity (0..1), unresolved (≤3 short
items the user still needs help with or questions left open), title (≤6 words). Use the language of the
conversation for topic/title/unresolved. Be conservative with emotion: neutral unless clearly expressed."""


async def analyze_turn(ctx: dict[str, Any], *, user_id: str, conversation_id: str) -> dict[str, Any]:
    wm = await working_memory.load(conversation_id)
    if wm is None or not wm.turns:
        return {}
    excerpt = "\n".join(f"{t.role.upper()}: {t.content}" for t in wm.turns[-8:])
    try:
        res = await get_llm().complete_json(
            [ChatMessage(role="system", content=ANALYZE_PROMPT), ChatMessage(role="user", content=excerpt)],
            TurnAnalysis,
            max_tokens=400,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("analyze_turn_failed", error=type(e).__name__)
        return {}
    await working_memory.update_fields(
        conversation_id,
        topic=res.topic or None,
        intent=res.intent,
        emotion=res.emotion,
        emotion_intensity=res.emotion_intensity,
        unresolved=res.unresolved[:3],
    )
    if res.title:
        async with session_scope() as db:
            conv = (
                await db.execute(
                    select(Conversation).where(Conversation.id == uuid.UUID(conversation_id), Conversation.user_id == uuid.UUID(user_id))
                )
            ).scalar_one_or_none()
            if conv is not None and not conv.title:
                conv.title = res.title[:200]
    return res.model_dump()


async def end_of_session(ctx: dict[str, Any], *, user_id: str, conversation_id: str) -> dict[str, int]:
    """Run after a voice session ends or a conversation goes idle: flush memory extraction."""
    return await extract_memories(ctx, user_id=user_id, conversation_id=conversation_id, force=True)


