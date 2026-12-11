"""Provider-neutral AI interfaces.

The companion, memory and multimodal services depend only on these protocols. Concrete providers
(DeepSeek via an OpenAI-compatible API, local models behind the inference server, test fakes)
are selected in `factory.py` from environment configuration.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, Field

Lang = Literal["vi", "en", "mixed", "unknown"]
Reasoning = Literal["off", "low", "high"]
EmbedKind = Literal["query", "document"]


# ── chat message model ───────────────────────────────────────────────────────
@dataclass(slots=True)
class TextPart:
    text: str
    type: Literal["text"] = "text"


@dataclass(slots=True)
class ImagePart:
    """An image for a multimodal model. `url` is an https URL or a `data:image/...;base64,` URL."""

    url: str
    detail: Literal["low", "high", "auto"] = "auto"
    type: Literal["image"] = "image"


ContentPart = TextPart | ImagePart


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""


@dataclass(slots=True)
class ChatMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[ContentPart] = ""
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None

    def text(self) -> str:
        if isinstance(self.content, str):
            return self.content
        return "".join(p.text for p in self.content if isinstance(p, TextPart))

    def has_images(self) -> bool:
        return not isinstance(self.content, str) and any(isinstance(p, ImagePart) for p in self.content)


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema


# ── streaming events ─────────────────────────────────────────────────────────
@dataclass(slots=True)
class TextDelta:
    text: str
    kind: Literal["text"] = "text"


@dataclass(slots=True)
class ToolCallEvent:
    call: ToolCall
    kind: Literal["tool_call"] = "tool_call"


@dataclass(slots=True)
class UsageEvent:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_prompt_tokens: int = 0
    kind: Literal["usage"] = "usage"


@dataclass(slots=True)
class FinishedEvent:
    reason: str | None
    kind: Literal["finished"] = "finished"


LLMEvent = TextDelta | ToolCallEvent | UsageEvent | FinishedEvent


@dataclass(slots=True)
class LLMCapabilities:
    streaming: bool = True
    tools: bool = True
    json_mode: bool = True
    vision: bool = False


class ProviderError(RuntimeError):
    """Raised when a provider call fails after retries."""


T = TypeVar("T", bound=BaseModel)


@runtime_checkable
class TextLLMProvider(Protocol):
    capabilities: LLMCapabilities
    model: str

    def stream_chat(
        self,
        messages: list[ChatMessage],
        *,
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning: Reasoning = "off",
    ) -> AsyncIterator[LLMEvent]: ...

    async def complete_json(
        self,
        messages: list[ChatMessage],
        schema: type[T],
        *,
        max_tokens: int | None = None,
        reasoning: Reasoning = "off",
    ) -> T: ...


# ── vision ───────────────────────────────────────────────────────────────────
@dataclass(slots=True)
class ImageInput:
    data: bytes
    mime_type: str
    image_id: str | None = None


class ImageContext(BaseModel):
    """Structured, model-independent description of an image, reusable in later turns."""

    caption: str = Field(description="One-sentence description")
    description: str = Field(default="", description="Detailed description, 2-5 sentences")
    objects: list[str] = Field(default_factory=list)
    visible_text: str = Field(default="", description="Verbatim text visible in the image, original language")
    people: str = Field(default="", description="People present, without identifying real individuals")
    setting: str = ""
    mood: str = ""
    answer: str = Field(default="", description="Direct answer to the user's question about the image, if any")


@runtime_checkable
class VisionProvider(Protocol):
    model: str

    async def analyze(self, images: list[ImageInput], *, question: str | None, language: Lang) -> ImageContext: ...


# ── embeddings ───────────────────────────────────────────────────────────────
@runtime_checkable
class EmbeddingProvider(Protocol):
    dim: int
    model: str

    async def embed(self, texts: list[str], *, kind: EmbedKind = "document") -> list[list[float]]: ...


@dataclass(slots=True)
class CollectedResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: UsageEvent | None = None


async def collect(stream: AsyncIterator[LLMEvent]) -> CollectedResponse:
    out = CollectedResponse()
    async for ev in stream:
        if isinstance(ev, TextDelta):
            out.text += ev.text
        elif isinstance(ev, ToolCallEvent):
            out.tool_calls.append(ev.call)
        elif isinstance(ev, UsageEvent):
            out.usage = ev
        elif isinstance(ev, FinishedEvent):
            out.finish_reason = ev.reason
    return out
