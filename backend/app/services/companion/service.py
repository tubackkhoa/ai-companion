"""Companion Intelligence Layer.

One entry point — `CompanionService.stream_reply` — serves text chat (SSE) and the LiveKit voice
agent alike, so personality, memory, language handling and persistence are identical across
modalities. It never blocks on memory consolidation: extraction and turn analysis are enqueued as
background jobs after the reply has streamed.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.metrics import TurnTimer
from app.database.session import session_scope
from app.repositories import conversations as conv_repo
from app.repositories.images import get_images
from app.repositories.settings import get_or_create_personality, get_or_create_profile
from app.services.companion.emotion import detect_emotion
from app.services.companion.language import detect_language, reply_language
from app.services.companion.personality import PersonalityConfig
from app.services.companion.prompt_builder import Mode, ProfileView, PromptContext, build_messages
from app.services.companion.tools import TOOLS, ToolContext, execute_tool, tool_result_json
from app.services.memory import working_memory
from app.services.memory.retrieval import RetrievedMemory
from app.services.memory.service import MemoryService, get_memory_service
from app.services.memory.working_memory import WMTurn, WorkingMemory
from app.services.multimodal import image_service
from app.services.providers.base import (
    ChatMessage,
    FinishedEvent,
    ProviderError,
    TextDelta,
    TextLLMProvider,
    ToolCall,
    ToolCallEvent,
    UsageEvent,
)
from app.services.providers.factory import get_llm
from app.workers.queue import JobQueue, get_queue

log = get_logger(__name__)
MAX_TOOL_ROUNDS = 2

FALLBACK_ERROR = {
    "vi": "Xin lỗi, mình đang gặp chút trục trặc kết nối. Bạn nói lại giúp mình được không?",
    "en": "Sorry, I'm having a little trouble connecting right now. Could you say that again?",
}


class ConversationNotFound(LookupError):
    pass


@dataclass(slots=True)
class ReplyEvent:
    type: Literal["meta", "delta", "tool", "done", "error"]
    data: dict[str, Any] = field(default_factory=dict)


_background: set[asyncio.Task[Any]] = set()


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)


async def drain_background(timeout: float = 10.0) -> None:
    """Wait for post-reply persistence tasks (tests / graceful shutdown)."""
    if _background:
        await asyncio.wait(list(_background), timeout=timeout)


class CompanionService:
    def __init__(
        self, llm: TextLLMProvider | None = None, memory: MemoryService | None = None, queue: JobQueue | None = None
    ) -> None:
        self._llm = llm
        self._memory = memory
        self._queue = queue

    @property
    def llm(self) -> TextLLMProvider:
        return self._llm or get_llm()

    @property
    def memory(self) -> MemoryService:
        return self._memory or get_memory_service()

    @property
    def queue(self) -> JobQueue:
        return self._queue or get_queue()

    async def _retrieve(self, user_id: uuid.UUID, query: str) -> list[RetrievedMemory]:
        async with session_scope() as db:
            return await self.memory.retrieve(db, user_id, query)

    async def stream_reply(
        self,
        *,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        text: str,
        image_ids: list[uuid.UUID] | None = None,
        modality: Literal["text", "voice"] = "text",
        mode: Mode = "text",
        stt_language: str | None = None,
        timer: TurnTimer | None = None,
        user_metrics: dict[str, Any] | None = None,
    ) -> AsyncIterator[ReplyEvent]:
        s = get_settings()
        timer = timer or TurnTimer()
        image_ids = list(image_ids or [])
        lang = detect_language(text, hint=stt_language)
        emotion = detect_emotion(text)

        wm = await working_memory.load(conversation_id)

        # ── 1. load context + persist the user turn (one short transaction) ──
        async with session_scope() as db:
            conv = await conv_repo.get_conversation(db, user_id, conversation_id)
            if conv is None:
                raise ConversationNotFound(str(conversation_id))
            personality = PersonalityConfig.from_model(await get_or_create_personality(db, user_id))
            profile_m = await get_or_create_profile(db, user_id)
            profile = ProfileView.from_model(profile_m)
            memory_enabled = profile_m.memory_enabled
            images = await get_images(db, user_id, image_ids)
            image_ids = [i.id for i in images]  # drop ids the user doesn't own
            if wm is None:
                wm = WorkingMemory(conversation_id=str(conversation_id), loaded_from_db=True)
                for m in await conv_repo.list_messages(db, user_id, conversation_id, limit=s.working_memory_turns):
                    wm.add_turn(WMTurn(role=m.role, content=m.content, lang=m.language, modality=m.modality,
                                       ts=m.created_at.timestamp(), interrupted=m.interrupted))
                wm.user_turns = await conv_repo.count_user_messages(db, user_id, conversation_id)
            user_msg = await conv_repo.add_message(
                db, user_id=user_id, conversation_id=conversation_id, role="user", content=text,
                language=lang.lang if lang.lang != "unknown" else None, modality=modality, image_ids=image_ids,
                emotion=emotion.label if emotion.label != "neutral" else None, metrics=user_metrics,
            )
            if conv.language is None and lang.lang in ("vi", "en", "mixed"):
                conv.language = lang.dominant
            processed = conv.memory_processed_count
        timer.mark("context_loaded")

        preferred = personality.preferred_language if personality.preferred_language != "auto" else profile.language_pref
        reply_lang = reply_language(lang, preferred=preferred, recent=wm.lang_history)

        # ── 2. memories + image context, in parallel, time-bounded ──
        attach_images = bool(images) and self.llm.capabilities.vision
        retrieval_q = text if not wm.topic else f"{text}\n({wm.topic})"
        t_ret = time.perf_counter()
        retrieval_task = (
            asyncio.create_task(self._retrieve(user_id, retrieval_q)) if memory_enabled and text.strip() else None
        )
        image_ctx_lines: list[str] = []
        image_parts = []
        if images:
            for img in images:
                image_service.schedule_analysis(user_id, img.id, language=reply_lang)
            if attach_images:
                image_parts = await image_service.image_parts(images)
            else:
                await image_service.ensure_contexts(user_id, image_ids, timeout_s=20.0, language=reply_lang)
                async with session_scope() as db:
                    image_ctx_lines = [image_service.context_line(i) for i in await get_images(db, user_id, image_ids)]
        memories: list[RetrievedMemory] = []
        if retrieval_task is not None:
            try:
                memories = await asyncio.wait_for(retrieval_task, s.memory_retrieval_timeout_ms / 1000)
            except TimeoutError:
                log.warning("memory_retrieval_timeout", timeout_ms=s.memory_retrieval_timeout_ms)
            except Exception as e:  # noqa: BLE001 — degrade gracefully, never fail the reply
                log.warning("memory_retrieval_failed", error=type(e).__name__)
        retrieval_ms = round((time.perf_counter() - t_ret) * 1000, 1)
        timer.marks["retrieval_ms"] = retrieval_ms

        ctx = PromptContext(
            personality=personality, profile=profile, reply_language=reply_lang, user_language=lang.lang, mode=mode,
            now=datetime.now(UTC), memories=memories, working=wm, history=list(wm.turns), user_text=text,
            user_image_parts=image_parts, user_image_context=image_ctx_lines, emotion=emotion,
        )
        messages = build_messages(ctx)
        timer.mark("prompt_ready")

        yield ReplyEvent("meta", {
            "user_message_id": str(user_msg.id),
            "language": lang.lang,
            "reply_language": reply_lang,
            "emotion": emotion.label,
            "memories": [{"id": str(r.memory.id), "content": r.memory.content, "score": round(r.score, 3)} for r in memories],
            "image_ids": [str(i) for i in image_ids],
        })

        # ── 3. generate (with a bounded tool loop) ──
        reply_text = ""
        completed = False
        error: str | None = None
        tool_log: list[dict[str, Any]] = []
        usage: UsageEvent | None = None
        tool_ctx = ToolContext(user_id=user_id, conversation_id=conversation_id, timezone=profile.timezone,
                               memory=self.memory, memory_enabled=memory_enabled)
        max_tokens = s.llm_max_tokens_voice if mode in ("voice", "both") else s.llm_max_tokens_text
        try:
            for round_no in range(MAX_TOOL_ROUNDS + 1):
                calls: list[ToolCall] = []
                round_text = ""
                tools = TOOLS if round_no < MAX_TOOL_ROUNDS else None
                async for ev in self.llm.stream_chat(messages, tools=tools, max_tokens=max_tokens, reasoning="off"):
                    if isinstance(ev, TextDelta):
                        if not reply_text:
                            timer.mark("llm_ttft_ms")
                        reply_text += ev.text
                        round_text += ev.text
                        yield ReplyEvent("delta", {"text": ev.text})
                    elif isinstance(ev, ToolCallEvent):
                        calls.append(ev.call)
                    elif isinstance(ev, UsageEvent):
                        usage = ev
                    elif isinstance(ev, FinishedEvent):
                        pass
                if not calls:
                    break
                messages.append(ChatMessage(role="assistant", content=round_text, tool_calls=calls))
                for call in calls:
                    yield ReplyEvent("tool", {"name": call.name})
                    result = await execute_tool(call, tool_ctx)
                    tool_log.append({"name": call.name, "arguments": call.arguments, "ok": "error" not in result})
                    messages.append(ChatMessage(role="tool", content=tool_result_json(result), tool_call_id=call.id))
            completed = True
        except ProviderError as e:
            error = str(e)
            log.error("llm_failed", error=error, conversation_id=str(conversation_id))
        finally:
            timer.mark("llm_done_ms")
            metrics = {**timer.as_dict()}
            if usage:
                metrics.update(prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                               cached_prompt_tokens=usage.cached_prompt_tokens)
            # Persist and schedule background work without blocking (and survive cancellation on barge-in).
            _spawn(self._finalize(
                user_id=user_id, conversation_id=conversation_id, wm=wm, user_text=text, user_lang=lang.lang,
                modality=modality, images=images, reply_text=reply_text, reply_lang=reply_lang,
                interrupted=not completed and error is None, tool_log=tool_log, metrics=metrics,
                processed=processed, memory_enabled=memory_enabled, user_msg_ts=user_msg.created_at.timestamp(),
            ))

        if error is not None:
            fallback = FALLBACK_ERROR[reply_lang]
            yield ReplyEvent("error", {"message": fallback, "code": "llm_unavailable"})
            return
        yield ReplyEvent("done", {"metrics": metrics, "reply_language": reply_lang})

    async def _finalize(
        self, *, user_id: uuid.UUID, conversation_id: uuid.UUID, wm: WorkingMemory, user_text: str, user_lang: str,
        modality: str, images: list, reply_text: str, reply_lang: str, interrupted: bool, tool_log: list[dict[str, Any]],
        metrics: dict[str, Any], processed: int, memory_enabled: bool, user_msg_ts: float,
    ) -> None:
        s = get_settings()
        try:
            async with session_scope() as db:
                if reply_text.strip():
                    await conv_repo.add_message(
                        db, user_id=user_id, conversation_id=conversation_id, role="assistant", content=reply_text,
                        language=reply_lang, modality=modality, interrupted=interrupted,
                        tool_calls=tool_log or None, metrics=metrics,
                    )
                user_turns = await conv_repo.count_user_messages(db, user_id, conversation_id)
            wm.add_turn(WMTurn(role="user", content=user_text, lang=user_lang if user_lang != "unknown" else None,
                               modality=modality, ts=user_msg_ts,
                               images=[{"id": str(i.id), "caption": (i.vision_context or {}).get("caption", "")} for i in images]))
            if reply_text.strip():
                wm.add_turn(WMTurn(role="assistant", content=reply_text, lang=reply_lang, modality=modality,
                                   ts=time.time(), interrupted=interrupted))
            await working_memory.save(wm)

            q = self.queue
            await q.enqueue("analyze_turn", job_id=f"analyze:{conversation_id}:{user_turns}",
                            user_id=str(user_id), conversation_id=str(conversation_id))
            if memory_enabled:
                if user_turns - processed >= s.memory_extract_every_n_user_turns:
                    await q.enqueue("extract_memories", job_id=f"extract:{conversation_id}:{user_turns}",
                                    user_id=str(user_id), conversation_id=str(conversation_id))
                await q.enqueue("extract_memories", job_id=f"extract-idle:{conversation_id}:{user_turns}",
                                defer_s=s.memory_extract_idle_seconds, user_id=str(user_id),
                                conversation_id=str(conversation_id), expected_user_turns=user_turns)
        except Exception as e:  # noqa: BLE001
            log.error("finalize_failed", error=type(e).__name__, conversation_id=str(conversation_id))


_default: CompanionService | None = None


def get_companion_service() -> CompanionService:
    global _default
    if _default is None:
        _default = CompanionService()
    return _default


def set_companion_service(svc: CompanionService | None) -> None:
    global _default
    _default = svc
