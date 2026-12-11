from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MemoryKind = Literal["profile", "episodic", "semantic"]


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    category: str | None
    content: str
    language: str | None
    importance: float
    confidence: float
    status: str
    source: str
    source_conversation_id: uuid.UUID | None
    event_at: datetime | None
    expires_at: datetime | None
    access_count: int
    created_at: datetime
    updated_at: datetime


class MemoryCreate(BaseModel):
    kind: MemoryKind = "semantic"
    content: str = Field(min_length=1, max_length=2000)
    category: str | None = Field(default=None, max_length=40)
    importance: float = Field(default=0.6, ge=0, le=1)


class MemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=2000)
    importance: float | None = Field(default=None, ge=0, le=1)
    kind: MemoryKind | None = None


class MemorySearchHit(BaseModel):
    memory: MemoryOut
    score: float
    similarity: float


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    preferred_name: str | None
    address_form: str | None
    language_pref: str
    interests: list[str]
    hobbies: list[str]
    goals: list[str]
    relationships: list[dict[str, Any]]
    preferences: dict[str, Any]
    communication_style: str | None
    occupation: str | None
    location: str | None
    timezone: str | None
    memory_enabled: bool
    retention_days: int | None


class ProfileUpdate(BaseModel):
    preferred_name: str | None = Field(default=None, max_length=120)
    address_form: str | None = Field(default=None, max_length=32)
    language_pref: Literal["auto", "vi", "en"] | None = None
    interests: list[str] | None = None
    hobbies: list[str] | None = None
    goals: list[str] | None = None
    relationships: list[dict[str, Any]] | None = None
    preferences: dict[str, Any] | None = None
    communication_style: str | None = Field(default=None, max_length=500)
    occupation: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    memory_enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
