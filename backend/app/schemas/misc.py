from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    mime_type: str
    width: int
    height: int
    size_bytes: int
    vision_status: str
    vision_context: dict[str, Any] | None
    created_at: datetime


class LiveKitTokenIn(BaseModel):
    conversation_id: uuid.UUID | None = None


class LiveKitTokenOut(BaseModel):
    token: str
    url: str
    room: str
    conversation_id: uuid.UUID
    identity: str
