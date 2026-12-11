from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, Timestamps, UUIDPk


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    profile: Mapped[UserProfile] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )


class UserProfile(Timestamps, Base):
    """Stable user facts (profile memory). Each field's provenance lives in `field_meta`."""

    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    preferred_name: Mapped[str | None] = mapped_column(String(120))
    # How the companion should address the user in Vietnamese (anh / chị / em / bạn / tên riêng).
    address_form: Mapped[str | None] = mapped_column(String(32))
    language_pref: Mapped[str] = mapped_column(String(8), default="auto", nullable=False)  # auto|vi|en
    interests: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    hobbies: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    goals: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    relationships: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    communication_style: Mapped[str | None] = mapped_column(Text)
    occupation: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    timezone: Mapped[str | None] = mapped_column(String(64))
    field_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    # Privacy
    memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    retention_days: Mapped[int | None] = mapped_column(Integer)  # None = keep until deleted

    user: Mapped[User] = relationship(back_populates="profile")
