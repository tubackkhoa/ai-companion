"""Scripted fakes used by tests (and selectable with LLM_PROVIDER=fake for UI development)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

from app.services.providers.base import (
    ChatMessage,
    FinishedEvent,
    ImageContext,
    ImageInput,
    Lang,
    LLMCapabilities,
    LLMEvent,
    Reasoning,
    T,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolSpec,
    UsageEvent,
)

Responder = Callable[[list[ChatMessage], list[ToolSpec] | None], str | list[ToolCall]]


LONG_VI = (
    "Ngày xửa ngày xưa, ở một ngôi làng nhỏ ven sông, có một cô bé rất thích ngắm sao. "
    "Mỗi tối, cô ngồi trên mái nhà và đếm từng ngôi sao một. "
    "Một hôm, cô thấy một ngôi sao rơi xuống cánh đồng phía sau làng. "
    "Cô chạy thật nhanh ra đó và tìm thấy một viên đá nhỏ phát sáng. "
    "Từ đó, mỗi khi buồn, cô lại cầm viên đá lên và mỉm cười."
)


def _default_responder(messages: list[ChatMessage], tools: list[ToolSpec] | None) -> str:
    last = next((m for m in reversed(messages) if m.role == "user"), None)
    text = last.text() if last else ""
    if "kể chuyện" in text.lower() or "story" in text.lower():
        return LONG_VI
    if any(ch in text for ch in "ăâđêôơưáàảãạ"):
        return "Mình nghe nè. Bạn kể tiếp đi!"
    return "I'm listening. Tell me more!"


class FakeLLM:
    def __init__(self, responder: Responder | None = None, json_responder: Callable[[list[ChatMessage], type], Any] | None = None) -> None:
        self.model = "fake"
        self.capabilities = LLMCapabilities(vision=True)
        self.responder = responder or _default_responder
        self.json_responder = json_responder
        self.calls: list[list[ChatMessage]] = []

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        *,
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning: Reasoning = "off",
    ) -> AsyncIterator[LLMEvent]:
        self.calls.append(list(messages))
        out = self.responder(messages, tools)
        if isinstance(out, list):
            for call in out:
                yield ToolCallEvent(call)
            yield FinishedEvent("tool_calls")
            return
        for i in range(0, len(out), 6):
            yield TextDelta(out[i : i + 6])
        yield UsageEvent(prompt_tokens=10, completion_tokens=len(out) // 4)
        yield FinishedEvent("stop")

    async def complete_json(
        self, messages: list[ChatMessage], schema: type[T], *, max_tokens: int | None = None, reasoning: Reasoning = "off"
    ) -> T:
        self.calls.append(list(messages))
        if self.json_responder is None:
            return schema.model_validate({})
        data = self.json_responder(messages, schema)
        return schema.model_validate_json(json.dumps(data)) if not isinstance(data, schema) else data


class FakeVision:
    def __init__(self, context: ImageContext | None = None) -> None:
        self.model = "fake-vision"
        self.context = context or ImageContext(
            caption="A orange cat sleeping on a laptop keyboard",
            description="An orange tabby cat is curled up asleep on an open laptop.",
            objects=["cat", "laptop"],
        )
        self.calls = 0

    async def analyze(self, images: list[ImageInput], *, question: str | None, language: Lang) -> ImageContext:
        self.calls += 1
        return self.context
