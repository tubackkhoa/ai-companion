from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import utcnow
from app.models import Conversation, Message


async def create_conversation(db: AsyncSession, user_id: uuid.UUID, title: str | None = None) -> Conversation:
    conv = Conversation(user_id=user_id, title=title)
    db.add(conv)
    await db.flush()
    return conv


async def get_conversation(db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation | None:
    res = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    )
    return res.scalar_one_or_none()


async def list_conversations(
    db: AsyncSession, user_id: uuid.UUID, *, limit: int = 50, include_archived: bool = False
) -> list[Conversation]:
    q = select(Conversation).where(Conversation.user_id == user_id)
    if not include_archived:
        q = q.where(Conversation.archived.is_(False))
    q = q.order_by(Conversation.last_message_at.desc()).limit(limit)
    return list((await db.execute(q)).scalars())


async def delete_conversation(db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
    res = await db.execute(
        delete(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    )
    return (res.rowcount or 0) > 0


async def add_message(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    role: str,
    content: str,
    language: str | None = None,
    modality: str = "text",
    image_ids: list[uuid.UUID] | None = None,
    emotion: str | None = None,
    interrupted: bool = False,
    tool_calls: list[dict[str, Any]] | None = None,
    metrics: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> Message:
    msg = Message(
        user_id=user_id,
        conversation_id=conversation_id,
        role=role,
        content=content,
        language=language,
        modality=modality,
        image_ids=image_ids or [],
        emotion=emotion,
        interrupted=interrupted,
        tool_calls=tool_calls,
        metrics=metrics,
        created_at=created_at or utcnow(),
    )
    db.add(msg)
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .values(last_message_at=msg.created_at, message_count=Conversation.message_count + 1)
    )
    await db.flush()
    return msg


async def list_messages(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID, *, limit: int = 100, before: datetime | None = None
) -> list[Message]:
    q = select(Message).where(Message.conversation_id == conversation_id, Message.user_id == user_id)
    if before is not None:
        q = q.where(Message.created_at < before)
    q = q.order_by(Message.created_at.desc()).limit(limit)
    rows = list((await db.execute(q)).scalars())
    rows.reverse()
    return rows


async def count_user_messages(db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID) -> int:
    from sqlalchemy import func

    res = await db.execute(
        select(func.count()).select_from(Message).where(
            Message.conversation_id == conversation_id, Message.user_id == user_id, Message.role == "user"
        )
    )
    return int(res.scalar_one())


async def mark_last_assistant_interrupted(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID, spoken_text: str | None
) -> Message | None:
    """Voice barge-in: record that the latest assistant reply was cut off, keeping only what the
    user actually heard (the full generated text is preserved in metrics.generated_text)."""
    res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.user_id == user_id, Message.role == "assistant")
        .order_by(Message.created_at.desc())
        .limit(4)
    )
    candidates = list(res.scalars())
    if not candidates:
        return None
    # A follow-up reply may already be stored; match the interrupted one by what was spoken.
    head = (spoken_text or "").strip()[:24]
    msg = next((m for m in candidates if head and m.content.strip().startswith(head)), candidates[0])
    msg.interrupted = True
    if spoken_text and spoken_text.strip() and spoken_text.strip() != msg.content.strip():
        msg.metrics = {**(msg.metrics or {}), "generated_text": msg.content}
        msg.content = spoken_text.strip()
    return msg
