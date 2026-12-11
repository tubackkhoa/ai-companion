from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.core.rate_limit import rate_limit
from app.repositories import conversations as repo
from app.schemas.conversation import (
    ConversationCreate,
    ConversationOut,
    ConversationUpdate,
    MessageOut,
    SendMessageIn,
)
from app.services.companion.service import ConversationNotFound, get_companion_service
from app.services.memory import working_memory

router = APIRouter(prefix="/conversations", tags=["conversations"])
_msg_limit = rate_limit("messages", lambda: get_settings().rate_limit_messages_per_min)


@router.get("", response_model=list[ConversationOut])
async def list_conversations(user: CurrentUser, db: DB, limit: int = Query(50, le=200), include_archived: bool = False):
    return await repo.list_conversations(db, user.id, limit=limit, include_archived=include_archived)


@router.post("", response_model=ConversationOut, status_code=201)
async def create_conversation(body: ConversationCreate, user: CurrentUser, db: DB):
    return await repo.create_conversation(db, user.id, body.title)


async def _get_or_404(db, user_id: uuid.UUID, cid: uuid.UUID):
    conv = await repo.get_conversation(db, user_id, cid)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


@router.get("/{cid}", response_model=ConversationOut)
async def get_conversation(cid: uuid.UUID, user: CurrentUser, db: DB):
    return await _get_or_404(db, user.id, cid)


@router.patch("/{cid}", response_model=ConversationOut)
async def update_conversation(cid: uuid.UUID, body: ConversationUpdate, user: CurrentUser, db: DB):
    conv = await _get_or_404(db, user.id, cid)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(conv, k, v)
    await db.flush()
    return conv


@router.delete("/{cid}", status_code=204)
async def delete_conversation(cid: uuid.UUID, user: CurrentUser, db: DB) -> None:
    if not await repo.delete_conversation(db, user.id, cid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    await working_memory.delete(cid)


@router.get("/{cid}/messages", response_model=list[MessageOut])
async def list_messages(cid: uuid.UUID, user: CurrentUser, db: DB, limit: int = Query(100, le=500), before: datetime | None = None):
    await _get_or_404(db, user.id, cid)
    return await repo.list_messages(db, user.id, cid, limit=limit, before=before)


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


@router.post("/{cid}/messages", dependencies=[Depends(_msg_limit)])
async def send_message(cid: uuid.UUID, body: SendMessageIn, user: CurrentUser, db: DB) -> StreamingResponse:
    """Send a user message; the companion's reply streams back as Server-Sent Events:
    `meta` → `delta`* → (`tool`*) → `done` | `error`."""
    if not body.content.strip() and not body.image_ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Message is empty")
    await _get_or_404(db, user.id, cid)
    user_id = user.id
    await db.commit()  # release the request session before the long-lived stream starts

    async def gen() -> AsyncIterator[bytes]:
        try:
            async for ev in get_companion_service().stream_reply(
                user_id=user_id, conversation_id=cid, text=body.content, image_ids=body.image_ids,
                modality="text", mode="both" if body.response_mode == "both" else "text",
            ):
                yield _sse(ev.type, ev.data)
        except ConversationNotFound:
            yield _sse("error", {"message": "Conversation not found", "code": "not_found"})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
