from __future__ import annotations

import httpx
from fastapi import APIRouter

from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.repositories.settings import get_or_create_personality, get_or_create_voice_settings
from app.schemas.settings import PersonalityOut, PersonalityUpdate, VoiceSettingsOut, VoiceSettingsUpdate

router = APIRouter(tags=["settings"])


@router.get("/personality", response_model=PersonalityOut)
async def get_personality(user: CurrentUser, db: DB):
    return await get_or_create_personality(db, user.id)


@router.patch("/personality", response_model=PersonalityOut)
async def update_personality(body: PersonalityUpdate, user: CurrentUser, db: DB):
    p = await get_or_create_personality(db, user.id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    await db.flush()
    return p


@router.get("/voice-settings", response_model=VoiceSettingsOut)
async def get_voice_settings(user: CurrentUser, db: DB):
    return await get_or_create_voice_settings(db, user.id)


@router.patch("/voice-settings", response_model=VoiceSettingsOut)
async def update_voice_settings(body: VoiceSettingsUpdate, user: CurrentUser, db: DB):
    v = await get_or_create_voice_settings(db, user.id)
    for k, val in body.model_dump(exclude_unset=True).items():
        setattr(v, k, val)
    await db.flush()
    return v


@router.get("/voices")
async def list_voices(user: CurrentUser) -> dict:
    """Voices offered by the local TTS engine (proxied from the inference server)."""
    s = get_settings()
    try:
        async with httpx.AsyncClient(base_url=s.inference_url, timeout=5,
                                     headers={"Authorization": f"Bearer {s.inference_api_key}"}) as c:
            r = await c.get("/voices")
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError:
        return {"voices": [], "default": s.tts_default_voice, "available": False}
