"""Adapts the Companion Intelligence Layer to LiveKit's LLM interface.

LiveKit owns audio, turn-taking and interruptions; this adapter hands each completed user turn to
`CompanionService.stream_reply` (memory retrieval, personality, bilingual rules, tools,
persistence) and streams the reply text back to LiveKit's TTS pipeline. Interruptions cancel this
stream; the service persists the partial reply as `interrupted`."""

from __future__ import annotations

import uuid

from livekit.agents import APIConnectOptions, llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, NotGivenOr

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.companion.service import (
    FALLBACK_ERROR,
    CompanionService,
    ConversationNotFound,
    get_companion_service,
)
from voice_agent.state import VoiceState

log = get_logger("voice.llm")


class CompanionLLM(llm.LLM):
    def __init__(self, *, state: VoiceState, service: CompanionService | None = None) -> None:
        super().__init__()
        self._state = state
        self._service = service

    @property
    def model(self) -> str:
        return get_settings().llm_model

    @property
    def provider(self) -> str:
        return "companion"

    @property
    def service(self) -> CompanionService:
        return self._service or get_companion_service()

    def chat(
        self,
        *,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool] | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls: NotGivenOr[bool] = NOT_GIVEN,
        tool_choice: NotGivenOr[llm.ToolChoice] = NOT_GIVEN,
        extra_kwargs: NotGivenOr[dict] = NOT_GIVEN,
    ) -> CompanionLLMStream:
        # No retries: a retry would persist the user turn twice. Failures produce a spoken fallback.
        return CompanionLLMStream(self, chat_ctx=chat_ctx, tools=tools or [],
                                  conn_options=APIConnectOptions(max_retry=0, timeout=conn_options.timeout))


def _last_user_text(chat_ctx: llm.ChatContext) -> str:
    for item in reversed(chat_ctx.items):
        if getattr(item, "type", None) == "message" and item.role == "user":
            return item.text_content or ""
    return ""


class CompanionLLMStream(llm.LLMStream):
    def __init__(self, companion: CompanionLLM, **kw) -> None:
        super().__init__(companion, **kw)
        self._companion = companion

    def _send(self, text: str) -> None:
        self._event_ch.send_nowait(llm.ChatChunk(id=uuid.uuid4().hex, delta=llm.ChoiceDelta(role="assistant", content=text)))

    async def _run(self) -> None:
        st = self._companion._state
        text = _last_user_text(self._chat_ctx).strip()
        lang_hint = st.last_language or st.dominant_language
        if not text:
            return
        user_metrics, st.pending_user_metrics = st.pending_user_metrics, {}
        try:
            async for ev in self._companion.service.stream_reply(
                user_id=st.user_id, conversation_id=st.conversation_id, text=text, modality="voice", mode="voice",
                stt_language=st.last_language, user_metrics=user_metrics or None,
            ):
                if ev.type == "delta":
                    self._send(ev.data["text"])
                elif ev.type == "meta":
                    st.dominant_language = ev.data.get("reply_language") or st.dominant_language
                    if ev.data.get("memories"):
                        await st.publish({"type": "memories", "items": ev.data["memories"]})
                elif ev.type == "error":
                    self._send(ev.data["message"])
                    await st.publish({"type": "error", "code": ev.data.get("code"), "message": ev.data["message"]})
                elif ev.type == "done":
                    m = {**user_metrics, **ev.data.get("metrics", {})}
                    st.turn_metrics.append(m)
                    await st.publish({"type": "turn_metrics", "metrics": m})
        except ConversationNotFound:
            log.error("voice_conversation_missing", conversation_id=str(st.conversation_id))
            self._send(FALLBACK_ERROR["vi" if lang_hint == "vi" else "en"])
