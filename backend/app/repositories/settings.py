from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CompanionPersonality, UserProfile, VoiceSettings
from app.services.companion.personality import DEFAULT_TRAITS


async def get_or_create_profile(db: AsyncSession, user_id: uuid.UUID) -> UserProfile:
    p = await db.get(UserProfile, user_id)
    if p is None:
        p = UserProfile(user_id=user_id, interests=[], hobbies=[], goals=[], relationships=[], preferences={}, field_meta={})
        db.add(p)
        await db.flush()
    return p


async def get_or_create_personality(db: AsyncSession, user_id: uuid.UUID) -> CompanionPersonality:
    p = await db.get(CompanionPersonality, user_id)
    if p is None:
        p = CompanionPersonality(user_id=user_id, traits=list(DEFAULT_TRAITS))
        db.add(p)
        await db.flush()
    return p


async def get_or_create_voice_settings(db: AsyncSession, user_id: uuid.UUID) -> VoiceSettings:
    v = await db.get(VoiceSettings, user_id)
    if v is None:
        v = VoiceSettings(user_id=user_id)
        db.add(v)
        await db.flush()
    return v
