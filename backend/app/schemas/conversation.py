from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    archived: bool | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str | None
    language: str | None
    archived: bool
    message_count: int
    created_at: datetime
    last_message_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    language: str | None
    modality: str
    image_ids: list[uuid.UUID]
    emotion: str | None
    interrupted: bool
    metrics: dict[str, Any] | None
    created_at: datetime


class SendMessageIn(BaseModel):
    content: str = Field(default="", max_length=8000)
    image_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    response_mode: Literal["text", "voice", "both"] = "text"
