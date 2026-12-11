from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import delete, select

from app.core.deps import ACCESS_COOKIE, DB, REFRESH_COOKIE, CurrentUser
from app.core.redis import get_redis
from app.models import Conversation, Memory, Message, User
from app.repositories.settings import get_or_create_personality, get_or_create_profile
from app.schemas.memory import MemoryOut, ProfileOut, ProfileUpdate
from app.services.multimodal.storage import get_storage

router = APIRouter(tags=["users"])


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user: CurrentUser, db: DB) -> ProfileOut:
    return ProfileOut.model_validate(await get_or_create_profile(db, user.id))


@router.patch("/profile", response_model=ProfileOut)
async def update_profile(body: ProfileUpdate, user: CurrentUser, db: DB) -> ProfileOut:
    p = await get_or_create_profile(db, user.id)
    changes = body.model_dump(exclude_unset=True)
    meta = dict(p.field_meta or {})
    for k, v in changes.items():
        setattr(p, k, v)
        meta[k] = {"source": "user", "explicit": True, "confidence": 1.0}  # user edits always win
    p.field_meta = meta
    await db.flush()
    return ProfileOut.model_validate(p)


@router.get("/me/export")
async def export_data(user: CurrentUser, db: DB) -> dict[str, Any]:
    """Privacy: export everything stored about the user (without embeddings or image bytes)."""
    profile = ProfileOut.model_validate(await get_or_create_profile(db, user.id)).model_dump(mode="json")
    personality = await get_or_create_personality(db, user.id)
    convs = (await db.execute(select(Conversation).where(Conversation.user_id == user.id))).scalars().all()
    msgs = (await db.execute(select(Message).where(Message.user_id == user.id).order_by(Message.created_at))).scalars().all()
    mems = (await db.execute(select(Memory).where(Memory.user_id == user.id))).scalars().all()
    return {
        "user": {"id": str(user.id), "email": user.email, "display_name": user.display_name},
        "profile": profile,
        "personality": {"name": personality.name, "traits": personality.traits},
        "conversations": [
            {
                "id": str(c.id),
                "title": c.title,
                "messages": [
                    {"role": m.role, "content": m.content, "created_at": m.created_at.isoformat(), "modality": m.modality}
                    for m in msgs
                    if m.conversation_id == c.id
                ],
            }
            for c in convs
        ],
        "memories": [MemoryOut.model_validate(m).model_dump(mode="json") for m in mems],
    }


@router.delete("/me", status_code=204)
async def delete_account(user: CurrentUser, db: DB, response: Response) -> Response:
    """Permanently delete the account, all rows (FK cascade) and uploaded files."""
    uid = user.id
    conv_ids = (await db.execute(select(Conversation.id).where(Conversation.user_id == uid))).scalars().all()
    await db.execute(delete(User).where(User.id == uid))
    await db.commit()
    await get_storage().delete_prefix(str(uid))
    if conv_ids:
        await get_redis().delete(*[f"wm:{cid}" for cid in conv_ids])
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    response.status_code = 204
    return response
