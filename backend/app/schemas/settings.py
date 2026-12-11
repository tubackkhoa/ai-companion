from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PersonalityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    traits: list[str]
    communication_style: str | None
    warmth: float
    humor: float
    formality: float
    expressiveness: float
    preferred_language: str
    response_length: str
    self_pronoun_vi: str
    custom_instructions: str | None


class PersonalityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    traits: list[str] | None = Field(default=None, max_length=12)
    communication_style: str | None = Field(default=None, max_length=500)
    warmth: float | None = Field(default=None, ge=0, le=1)
    humor: float | None = Field(default=None, ge=0, le=1)
    formality: float | None = Field(default=None, ge=0, le=1)
    expressiveness: float | None = Field(default=None, ge=0, le=1)
    preferred_language: Literal["auto", "vi", "en"] | None = None
    response_length: Literal["short", "medium", "long"] | None = None
    self_pronoun_vi: Literal["mình", "em", "tớ", "tôi", "chị", "anh"] | None = None
    custom_instructions: str | None = Field(default=None, max_length=1500)


class VoiceSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    voice: str | None
    speed: float
    response_mode: str
    stt_language: str
    interruption_sensitivity: str
    endpointing_patience: str


class VoiceSettingsUpdate(BaseModel):
    voice: str | None = Field(default=None, max_length=80)
    speed: float | None = Field(default=None, ge=0.7, le=1.4)
    response_mode: Literal["voice", "text", "both"] | None = None
    stt_language: Literal["auto", "vi", "en"] | None = None
    interruption_sensitivity: Literal["low", "medium", "high"] | None = None
    endpointing_patience: Literal["low", "medium", "high"] | None = None
