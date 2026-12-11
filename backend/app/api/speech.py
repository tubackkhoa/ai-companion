from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.core.rate_limit import rate_limit
from app.repositories.settings import get_or_create_voice_settings
from app.services.companion.response_style import to_speakable

router = APIRouter(tags=["voice"])
_limit = rate_limit("speech", lambda: get_settings().rate_limit_messages_per_min * 4)


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


@router.post("/speech", dependencies=[Depends(_limit)])
async def speak(body: SpeechIn, user: CurrentUser, db: DB) -> Response:
    """Synthesize text with the user's voice settings (used by text+voice response mode)."""
    s = get_settings()
    vs = await get_or_create_voice_settings(db, user.id)
    payload = {"text": to_speakable(body.text), "voice": vs.voice or s.tts_default_voice, "speed": vs.speed, "format": "wav"}
    try:
        async with httpx.AsyncClient(base_url=s.inference_url, timeout=60,
                                     headers={"Authorization": f"Bearer {s.inference_api_key}"}) as c:
            r = await c.post("/tts", json=payload)
            r.raise_for_status()
    except httpx.HTTPError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Speech service unavailable") from e
    return Response(r.content, media_type="audio/wav", headers={"Cache-Control": "no-store"})
