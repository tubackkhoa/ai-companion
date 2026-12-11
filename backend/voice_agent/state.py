"""Per-voice-session state shared by the STT/TTS/LLM plugins and the agent."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.core.logging import get_logger

log = get_logger("voice")


@dataclass
class VoiceState:
    user_id: uuid.UUID
    conversation_id: uuid.UUID
    session_id: uuid.UUID | None = None
    stt_language: str = "auto"  # user setting: auto|vi|en
    dominant_language: str | None = None
    last_language: str | None = None
    voice: str | None = None
    speed: float = 1.0
    agent_session: Any = None  # livekit AgentSession
    room: Any = None  # livekit rtc.Room (None in console mode)
    pending_user_metrics: dict[str, Any] = field(default_factory=dict)
    turn_metrics: list[dict[str, Any]] = field(default_factory=list)
    ignored_backchannels: int = 0

    def stt_hint(self) -> str | None:
        if self.stt_language in ("vi", "en"):
            return self.stt_language
        return None  # auto: let Whisper identify vi/en per utterance (supports switching mid-conversation)

    def agent_is_speaking(self) -> bool:
        """True while agent speech is playing or paused by a possible interruption."""
        s = self.agent_session
        if s is None:
            return False
        speech = getattr(s, "current_speech", None)
        if speech is not None and not speech.done():
            return True
        return getattr(s, "agent_state", None) == "speaking"

    async def publish(self, event: dict[str, Any]) -> None:
        """Send an application event to the frontend over the LiveKit data channel."""
        if self.room is None:
            return
        try:
            await self.room.local_participant.publish_data(
                json.dumps(event, ensure_ascii=False).encode(), reliable=True, topic="companion.events"
            )
        except Exception as e:  # noqa: BLE001
            log.debug("publish_failed", error=type(e).__name__)
