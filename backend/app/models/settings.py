from __future__ import annotations

import uuid

from sqlalchemy import Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Timestamps


class CompanionPersonality(Timestamps, Base):
    """Per-user companion personality. Provider-independent; rendered into the system prompt."""

    __tablename__ = "companion_personalities"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(60), default="Mai", nullable=False)
    traits: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    communication_style: Mapped[str | None] = mapped_column(Text)
    warmth: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    humor: Mapped[float] = mapped_column(Float, default=0.4, nullable=False)
    formality: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    expressiveness: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(8), default="auto", nullable=False)
    response_length: Mapped[str] = mapped_column(String(10), default="medium", nullable=False)
    self_pronoun_vi: Mapped[str] = mapped_column(String(16), default="mình", nullable=False)
    custom_instructions: Mapped[str | None] = mapped_column(Text)


class VoiceSettings(Timestamps, Base):
    __tablename__ = "voice_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    voice: Mapped[str | None] = mapped_column(String(80))  # None → server default voice
    speed: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    response_mode: Mapped[str] = mapped_column(String(12), default="voice", nullable=False)  # voice|text|both
    stt_language: Mapped[str] = mapped_column(String(8), default="auto", nullable=False)  # auto|vi|en
    interruption_sensitivity: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
    endpointing_patience: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
